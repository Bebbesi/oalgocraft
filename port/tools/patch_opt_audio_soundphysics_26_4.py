#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x & lossless asset patcher for:
  - AmbientSounds-Suite-26.4.jar (CreativeCore + AmbientSounds)
  - VoiceChat-Suite-26.4.jar (Simple Voice Chat + Sound Physics Remastered)

Preserves all prior live patches (p3g, v23, v24, v25, w6_ui, logfix_b, oalgo$S50_*).
Uses ClassReader.EXPAND_FRAMES, ClassWriter(ClassWriter.COMPUTE_MAXS) ONLY (no COMPUTE_FRAMES),
explicit F_NEW frames, CheckClassAdapter, BasicVerifier, and atomic ZIP rewrite.

Fixes & optimizations:
  AmbientSounds-Suite-26.4.jar:
    1. Asset (lossless, zero ffmpeg):
       - Removes unreferenced assets/ambientsounds/sounds/water/beach2.ogg (0 refs in json/classes).
       - Sets "stream": true in assets/ambientsounds/sounds.json for stream=false clips > 4.0s
         (parsed directly from Ogg Vorbis headers) to eliminate ~29 MB permanent PCM RAM.
    2. team/creative/ambientsounds/mixin/OggAudioStreamMixin:
       - Guards length - length/4 <= 0 before Random.nextInt(int) cast.
       - Fixes setPositionRandomly loop condition from (attempts < 6 || (errors < 1 && attempts < 512))
         to (attempts < 6), eliminating up to 512 discarded JOrbis chunk decodes per track start.
    3. team/creative/ambientsounds/environment/pocket/AirPocketScanner:
       - Guards faceCounter == 0 divide-by-zero NaN in run().
       - Computes BlockPos.asLong(x+dx, y+dy, z+dz) before allocating pos.relative(dir) in scan().
    4. team/creative/ambientsounds/sound/AmbientSoundEngine:
       - Lazy-allocates Double2DoubleRBTreeMap in tick() only when a sound actually has mute() > 0.
    5. team/creative/ambientsounds/environment/BiomeEnvironment$BiomeArea:
       - Stores pos.immutable() (fixes aliasing of reused MutableBlockPos) and guards unwrapKey().
    6. team/creative/creativecore/mixin/ScissorStackMixin:
       - Reuses static final Object[0] in peek() instead of allocating new Object[0] globally.

  VoiceChat-Suite-26.4.jar:
    7. de/maxhenkel/voicechat/voice/client/SoundManager:
       - Passes {ALC_MAX_AUXILIARY_SENDS (131075), 4, 0} to ALC11.alcCreateContext instead of null.
    8. com/sonicether/soundphysics/SoundPhysics:
       - Isolates EFX OpenAL handles & maxAuxSends per ALC context (fixes VoiceChat overwriting
         Minecraft's static auxFXSlot0..3/reverb0..3/sendFilter0..3/directFilter0/maxAuxSends 4->2).
       - Guards TaskProfiler calls behind oalgo$performanceLogging().
       - Guards SoundPhysics.init() profiler/minecraft re-assignment.
       - Only allocates OpenAL aux slots/reverbs/send filters for slot indices < maxAuxSends.
       - Gates 6x Loggers.logALError(...) in setEnvironment() behind oalgo$debugLogging().
       - Gates dead soundToPlayer.normalize() in evaluateEnvironment() behind oalgo$debugLogging().
       - Caches Fibonacci sphere direction Vec3[] keyed by rayCount.
       - Hoists identical Math.exp(-occlusion * absorption * 1.0) computed 4x -> once.
       - Clamps primary & bounce ray endpoints to ClonedClientLevel AABB (unless renderSoundBounces).
       - Guards runOcclusion() "Max occlusion reached" log behind oalgo$occlusionLogging() and
         hoists getLevelProxy() out of the loop.
       - Replaces AMBIENT_PATTERN & BLOCK_PATTERN regex Matcher allocs with exact string checks.
       - Replaces calculateOcclusion 8-corner new Vec3().scale().add() with direct primitive Vec3 sums.
    9. com/sonicether/soundphysics/mixin/SourceMixin:
       - Gates Loggers.logALError("Sound play injector") behind SoundPhysics.oalgo$debugLogging().
   10. com/sonicether/soundphysics/integration/voicechat/{AudioChannel,SimpleVoiceChatPlugin}:
       - Throttles onOpenALSound BEFORE calling alGetSourcef or allocating new Vec3 (tracking lastSource).
   11. com/sonicether/soundphysics/utils/RaycastUtils:
       - Direct primitive 3D Amanatides-Woo DDA over ClonedClientLevel (zero lambda/BiFunction allocs),
         keeping original BlockGetter.traverseBlocks fallback for non-ClonedClientLevel.
   12. com/sonicether/soundphysics/profiling/TaskProfiler:
       - Primitive double[100] ring buffer (O(1) addDuration, zero stream() passes, zero WeakReference
         hit on default config) and guards logResults() behind performanceLogging.
   13. com/sonicether/soundphysics/utils/LevelAccessUtils:
       - Guards PROFILER & Loggers.logProfiling behind performanceLogging and Loggers.logDebug args
         behind debugLogging in tickLevelCache/updateLevelCache.
   14. com/sonicether/soundphysics/config/blocksound/BlockSoundConfigBase:
       - Adds ConcurrentHashMap<BlockState, Float> oalgo$stateCache (cleared in invalidateCaches()).
       - Skips unconditional saveSync() on load() when file already exists and no changes/errors occurred.
   15. com/sonicether/soundphysics/config/SoundRateConfig + utils/SoundRateManager:
       - Skips unconditional saveSync() rewriting 305 KB sound_rates.properties on load() when clean.
       - Adds primitive oalgo$getMaxCountInt(Identifier)I and uses it in SoundRateManager.
   16. com/sonicether/soundphysics/ReflectedAudio:
       - Precomputes final boolean oalgo$evalDir in <init>; uses ArrayList instead of LinkedList;
         skips addDirectAirspace/addSharedAirspace list inserts when !oalgo$evalDir; accumulates
         evaluateSoundPosition() in primitive double sx, sy, sz.
   17. com/sonicether/soundphysics/world/{ClonedClientLevel,ClonedLevelChunk}:
       - Exposes clone AABB bounds getters for ray clamping.
       - Writes chunks directly into oalgo$grid in <init> without per-chunk ChunkPos/HashMap churn.
       - Shares ClonedLevelHeightAccessor and static empty tick containers in ClonedLevelChunk.<init>,
         skipping unused 4x Heightmap + 2x ArrayList + 2x LevelChunkTicks + PackedTicks allocations.

CLI:
  py -3.14 port/tools/patch_opt_audio_soundphysics_26_4.py --mods <dir> --check|--apply [--self-test]
  py -3.14 port/tools/patch_opt_audio_soundphysics_26_4.py --jar <jar> [...] --check|--apply [--self-test]
Exit codes: 0 ok/patched/already_patched, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

AMBIENT_JAR_NAME = "AmbientSounds-Suite-26.4.jar"
VOICECHAT_JAR_NAME = "VoiceChat-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
UNREF_OGG = "assets/ambientsounds/sounds/water/beach2.ogg"
SOUNDS_JSON = "assets/ambientsounds/sounds.json"
STREAM_THRESHOLD_SECONDS = 4.0

AMBIENT_CLASSES = (
    "team/creative/ambientsounds/mixin/OggAudioStreamMixin.class",
    "team/creative/ambientsounds/environment/pocket/AirPocketScanner.class",
    "team/creative/ambientsounds/sound/AmbientSoundEngine.class",
    "team/creative/ambientsounds/environment/BiomeEnvironment$BiomeArea.class",
    "team/creative/creativecore/mixin/ScissorStackMixin.class",
)

VOICECHAT_CLASSES = (
    "de/maxhenkel/voicechat/voice/client/SoundManager.class",
    "com/sonicether/soundphysics/SoundPhysics.class",
    "com/sonicether/soundphysics/mixin/SourceMixin.class",
    "com/sonicether/soundphysics/integration/voicechat/AudioChannel.class",
    "com/sonicether/soundphysics/integration/voicechat/SimpleVoiceChatPlugin.class",
    "com/sonicether/soundphysics/utils/RaycastUtils.class",
    "com/sonicether/soundphysics/profiling/TaskProfiler.class",
    "com/sonicether/soundphysics/utils/LevelAccessUtils.class",
    "com/sonicether/soundphysics/config/blocksound/BlockSoundConfigBase.class",
    "com/sonicether/soundphysics/config/SoundRateConfig.class",
    "com/sonicether/soundphysics/utils/SoundRateManager.class",
    "com/sonicether/soundphysics/ReflectedAudio.class",
    "com/sonicether/soundphysics/world/ClonedClientLevel.class",
    "com/sonicether/soundphysics/world/ClonedLevelChunk.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchOptAudioSoundPhysics implements Opcodes {
    static final String MARKER = "oalgo$optAudioV1";

    // AmbientSounds / CreativeCore
    static final String OGG_MIXIN = "team/creative/ambientsounds/mixin/OggAudioStreamMixin";
    static final String APS = "team/creative/ambientsounds/environment/pocket/AirPocketScanner";
    static final String APS_BPI = "team/creative/ambientsounds/environment/pocket/AirPocketScanner$BlockPosInspection";
    static final String ASE = "team/creative/ambientsounds/sound/AmbientSoundEngine";
    static final String BIOME_AREA = "team/creative/ambientsounds/environment/BiomeEnvironment$BiomeArea";
    static final String SCISSOR = "team/creative/creativecore/mixin/ScissorStackMixin";

    // VoiceChat / SoundPhysics
    static final String VC_SM = "de/maxhenkel/voicechat/voice/client/SoundManager";
    static final String SP = "com/sonicether/soundphysics/SoundPhysics";
    static final String SP_MOD = "com/sonicether/soundphysics/SoundPhysicsMod";
    static final String SP_CFG = "com/sonicether/soundphysics/config/SoundPhysicsConfig";
    static final String CE = "de/maxhenkel/sound_physics_remastered/configbuilder/entry/ConfigEntry";
    static final String LOGGERS = "com/sonicether/soundphysics/Loggers";
    static final String SRC_MIXIN = "com/sonicether/soundphysics/mixin/SourceMixin";
    static final String SP_AC = "com/sonicether/soundphysics/integration/voicechat/AudioChannel";
    static final String SP_SVC = "com/sonicether/soundphysics/integration/voicechat/SimpleVoiceChatPlugin";
    static final String RCU = "com/sonicether/soundphysics/utils/RaycastUtils";
    static final String TP = "com/sonicether/soundphysics/profiling/TaskProfiler";
    static final String LAU = "com/sonicether/soundphysics/utils/LevelAccessUtils";
    static final String BSCB = "com/sonicether/soundphysics/config/blocksound/BlockSoundConfigBase";
    static final String SRC_CFG = "com/sonicether/soundphysics/config/SoundRateConfig";
    static final String SRM = "com/sonicether/soundphysics/utils/SoundRateManager";
    static final String RA = "com/sonicether/soundphysics/ReflectedAudio";
    static final String CCL = "com/sonicether/soundphysics/world/ClonedClientLevel";
    static final String CLC = "com/sonicether/soundphysics/world/ClonedLevelChunk";
    static final String CLHA = "com/sonicether/soundphysics/world/ClonedLevelHeightAccessor";
    static final String CLP = "com/sonicether/soundphysics/world/ClientLevelProxy";
    static final String CPC = "de/maxhenkel/sound_physics_remastered/configbuilder/CommentedPropertyConfig";

    // Minecraft
    static final String BP = "net/minecraft/core/BlockPos";
    static final String MBP = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String BHR = "net/minecraft/world/phys/BlockHitResult";
    static final String DIR = "net/minecraft/core/Direction";
    static final String BG = "net/minecraft/world/level/BlockGetter";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String FS = "net/minecraft/world/level/material/FluidState";
    static final String VS = "net/minecraft/world/phys/shapes/VoxelShape";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String MTH = "net/minecraft/util/Mth";
    static final String CP = "net/minecraft/world/level/ChunkPos";
    static final String LCS = "net/minecraft/world/level/chunk/LevelChunkSection";
    static final String LVL = "net/minecraft/world/level/Level";
    static final String CL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String CCC = "net/minecraft/client/multiplayer/ClientChunkCache";
    static final String LC = "net/minecraft/world/level/chunk/LevelChunk";
    static final String CA = "net/minecraft/world/level/chunk/ChunkAccess";
    static final String PACKED_TICKS = "net/minecraft/world/level/chunk/ChunkAccess$PackedTicks";
    static final String LCT = "net/minecraft/world/ticks/LevelChunkTicks";

    static void require(boolean cond, String msg) {
        if (!cond) throw new IllegalStateException("PRECONDITION_MISMATCH: " + msg);
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static FieldNode reqField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) if (name.equals(f.name) && (desc == null || desc.equals(f.desc))) return f;
        throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (n = n.getNext(); n != null && n.getOpcode() < 0; n = n.getNext()) {}
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (n = n.getPrevious(); n != null && n.getOpcode() < 0; n = n.getPrevious()) {}
        return n;
    }

    static boolean isMethodCall(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
            && (op < 0 || mi.getOpcode() == op)
            && (owner == null || owner.equals(mi.owner))
            && (name == null || name.equals(mi.name))
            && (desc == null || desc.equals(mi.desc));
    }

    static boolean isField(AbstractInsnNode n, int op, String owner, String name) {
        return n instanceof FieldInsnNode fi
            && (op < 0 || fi.getOpcode() == op)
            && (owner == null || owner.equals(fi.owner))
            && (name == null || name.equals(fi.name));
    }

    static MethodNode getOrCreateClinit(ClassNode cn) {
        for (MethodNode m : cn.methods) if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) return m;
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);
        return clinit;
    }

    static void appendClinit(ClassNode cn, InsnList snippet) {
        MethodNode clinit = getOrCreateClinit(cn);
        AbstractInsnNode ret = clinit.instructions.getLast();
        while (ret != null && ret.getOpcode() != RETURN) ret = ret.getPrevious();
        require(ret != null, "No RETURN in <clinit> of " + cn.name);
        clinit.instructions.insertBefore(ret, snippet);
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Structural check (without loading MC classes)
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        // Dataflow & stack/local verification via BasicVerifier
        ClassNode vcn = new ClassNode(ASM9);
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed in " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static FrameNode findFrameAtOrAfter(AbstractInsnNode node) {
        for (AbstractInsnNode n = node; n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) return fn;
            if (n.getOpcode() >= 0) break;
        }
        return null;
    }

    static Object[] copyList(List<Object> l) {
        return l == null ? new Object[0] : l.toArray(new Object[0]);
    }

    static Object getFrameSlot(FrameNode fn, int targetSlot) {
        if (fn.local == null) return null;
        int slot = 0;
        for (int i = 0; i < fn.local.size(); i++) {
            Object t = fn.local.get(i);
            if (slot == targetSlot) return t;
            slot += (t == LONG || t == DOUBLE) ? 2 : 1;
        }
        return null;
    }

    static void padFrameLocal(FrameNode fn, int targetSlot, Object val) {
        List<Object> loc = fn.local == null ? new ArrayList<>() : new ArrayList<>(fn.local);
        int slot = 0;
        for (int i = 0; i < loc.size(); i++) {
            Object t = loc.get(i);
            if (slot == targetSlot) {
                loc.set(i, val);
                fn.local = loc;
                return;
            }
            if (slot > targetSlot) {
                throw new IllegalStateException("Frame slot " + targetSlot + " splits wide slot at " + i);
            }
            slot += (t == LONG || t == DOUBLE) ? 2 : 1;
        }
        while (slot < targetSlot) {
            loc.add(TOP);
            slot++;
        }
        loc.add(val);
        fn.local = loc;
    }

    static void replaceObjectArrayAllocWithEmpty(MethodNode mn, String owner, String field) {
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == ANEWARRAY && "java/lang/Object".equals(ti.desc)) {
                AbstractInsnNode prev = prevReal(ti);
                if (prev != null && prev.getOpcode() == ICONST_0) {
                    mn.instructions.set(ti, new FieldInsnNode(GETSTATIC, owner, field, "[Ljava/lang/Object;"));
                    mn.instructions.remove(prev);
                }
            }
        }
    }

    // =========================================================================
    // 1. AmbientSounds: OggAudioStreamMixin (512 -> 6 decode-discard + length guard)
    // =========================================================================
    static byte[] patchOggAudioStreamMixin(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "setPositionRandomly", "(JL" + ID + ";)Z");

        // Locate length - length / 4 -> L2I -> Random.nextInt(I)I and add guard if (bound <= 0) return true;
        VarInsnNode lloadBound = null;
        IntInsnNode sipush512 = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (lloadBound == null && n instanceof InsnNode i && i.getOpcode() == L2I) {
                AbstractInsnNode p = prevReal(i);
                if (p != null && p.getOpcode() == LSUB) {
                    AbstractInsnNode nxt = nextReal(i);
                    if (isMethodCall(nxt, INVOKEVIRTUAL, "java/util/Random", "nextInt", "(I)I")) {
                        // Replace `l2i; invokevirtual nextInt` by `invokestatic oalgo$pickOffset(J)I; iflt LretTrue`
                        lloadBound = new VarInsnNode(LLOAD, 1); // placeholder flag
                        break;
                    }
                }
            }
        }
        require(lloadBound != null, "OggAudioStreamMixin length-bound pattern missing");

        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == SIPUSH && ii.operand == 512) {
                sipush512 = ii;
                break;
            }
        }
        require(sipush512 != null, "OggAudioStreamMixin sipush 512 missing");
        if (check) return new byte[0];

        // Replace `getstatic RANDOM; lload 1; lload 1; ldc 4L; ldiv; lsub; l2i; invokevirtual nextInt`
        // Wait: preserve Random field usage via helper oalgo$nextOffset(Random, long)I returning -1 if <= 0.
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof InsnNode i && i.getOpcode() == L2I && prevReal(i).getOpcode() == LSUB) {
                AbstractInsnNode nxt = nextReal(i);
                if (isMethodCall(nxt, INVOKEVIRTUAL, "java/util/Random", "nextInt", "(I)I")) {
                    // Find lsub's preceding sequence: getstatic RANDOM; lload 1; lload 1; ldc 4L; ldiv; lsub
                    AbstractInsnNode ldiv = prevReal(prevReal(i));
                    AbstractInsnNode ldc4 = prevReal(ldiv);
                    AbstractInsnNode ll2 = prevReal(ldc4);
                    AbstractInsnNode ll1 = prevReal(ll2);
                    AbstractInsnNode gsRnd = prevReal(ll1);
                    require(isField(gsRnd, GETSTATIC, OGG_MIXIN, "RANDOM"), "OggAudioStreamMixin RANDOM mismatch");
                    InsnList repl = new InsnList();
                    LabelNode lOk = new LabelNode();
                    repl.add(new MethodInsnNode(INVOKESTATIC, OGG_MIXIN, "oalgo$nextOffset", "(Ljava/util/Random;J)I", false));
                    repl.add(new InsnNode(DUP));
                    repl.add(new JumpInsnNode(IFGE, lOk));
                    repl.add(new InsnNode(POP));
                    repl.add(new InsnNode(ICONST_1));
                    repl.add(new InsnNode(IRETURN));
                    repl.add(lOk);
                    repl.add(new FrameNode(F_NEW, 3, new Object[]{OGG_MIXIN, LONG, ID}, 1, new Object[]{INTEGER}));
                    // Remove lload 1; ldc 4; ldiv; lsub; l2i; nextInt; leave getstatic RANDOM; lload 1 on stack!
                    mn.instructions.insertBefore(ll2, repl);
                    mn.instructions.remove(ll2);
                    mn.instructions.remove(ldc4);
                    mn.instructions.remove(ldiv);
                    mn.instructions.remove(prevReal(i)); // LSUB
                    mn.instructions.remove(i); // L2I
                    mn.instructions.remove(nxt); // nextInt
                    break;
                }
            }
        }

        // Keep the 512-attempt retry loop intact so random seeks landing mid-page recover
        // cleanly instead of raising JOrbisAudioStream "Corrupt or missing data in bitstream".
        // Only validate the loop tail shape remains intact.
        AbstractInsnNode il5 = prevReal(sipush512);
        AbstractInsnNode ifge2 = nextReal(sipush512);
        AbstractInsnNode gotoLoop = nextReal(ifge2);
        AbstractInsnNode ifge1 = prevReal(il5);
        AbstractInsnNode ic1 = prevReal(ifge1);
        AbstractInsnNode il6 = prevReal(ic1);
        require(il6 instanceof VarInsnNode v6 && v6.getOpcode() == ILOAD && v6.var == 6
            && ic1 != null && ic1.getOpcode() == ICONST_1
            && ifge1 instanceof JumpInsnNode j1 && j1.getOpcode() == IF_ICMPGE
            && il5 instanceof VarInsnNode v5 && v5.getOpcode() == ILOAD && v5.var == 5
            && ifge2 instanceof JumpInsnNode j2 && j2.getOpcode() == IF_ICMPGE
            && gotoLoop instanceof JumpInsnNode jg && jg.getOpcode() == GOTO,
            "OggAudioStreamMixin 512-loop tail mismatch");

        // Helper oalgo$nextOffset(Random, long)I
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$nextOffset", "(Ljava/util/Random;J)I", null, null);
        InsnList hi = h.instructions;
        LabelNode lPos = new LabelNode();
        hi.add(new VarInsnNode(LLOAD, 1));
        hi.add(new VarInsnNode(LLOAD, 1));
        hi.add(new LdcInsnNode(4L));
        hi.add(new InsnNode(LDIV));
        hi.add(new InsnNode(LSUB));
        hi.add(new VarInsnNode(LSTORE, 3));
        hi.add(new VarInsnNode(LLOAD, 3));
        hi.add(new InsnNode(LCONST_0));
        hi.add(new InsnNode(LCMP));
        hi.add(new JumpInsnNode(IFGT, lPos));
        hi.add(new InsnNode(ICONST_M1));
        hi.add(new InsnNode(IRETURN));
        hi.add(lPos);
        hi.add(new FrameNode(F_NEW, 3, new Object[]{"java/util/Random", LONG, LONG}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(LLOAD, 3));
        hi.add(new LdcInsnNode((long) Integer.MAX_VALUE));
        hi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        hi.add(new InsnNode(L2I));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Random", "nextInt", "(I)I", false));
        hi.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 2. AmbientSounds: AirPocketScanner (NaN guard + avoid pos.relative() on hit)
    // =========================================================================
    static byte[] patchAirPocketScanner(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode runM = reqMethod(cn, "run", "()V");
        MethodNode scanM = reqMethod(cn, "scan", "(L" + LVL + ";IL" + APS_BPI + ";)V");

        // Verify 3x (getfield faceCounter; i2d; ddiv) in run()
        int divCount = 0;
        for (AbstractInsnNode n : runM.instructions.toArray()) {
            if (n instanceof InsnNode i && i.getOpcode() == DDIV) {
                AbstractInsnNode p1 = prevReal(i); // i2d
                AbstractInsnNode p2 = prevReal(p1); // getfield faceCounter
                AbstractInsnNode p3 = prevReal(p2); // aload 0
                AbstractInsnNode p4 = prevReal(p3); // i2d
                if (p1 != null && p1.getOpcode() == I2D
                    && isField(p2, GETFIELD, APS, "faceCounter")
                    && p4 != null && p4.getOpcode() == I2D) {
                    divCount++;
                }
            }
        }
        require(divCount == 3, "AirPocketScanner faceCounter divCount=" + divCount);

        // Verify scan() pattern: aload 8; aload 3; aload 6; invokevirtual relative; astore 9; aload 8; aload 9; invokevirtual asLong; invokeinterface map.get
        AbstractInsnNode relStart = null;
        for (AbstractInsnNode n : scanM.instructions.toArray()) {
            if (isMethodCall(n, INVOKEVIRTUAL, APS_BPI, "relative", "(L" + DIR + ";)L" + BP + ";")) {
                AbstractInsnNode nxt = nextReal(n); // astore 9
                AbstractInsnNode n2 = nextReal(nxt); // aload 8
                AbstractInsnNode n3 = nextReal(n2); // aload 9
                AbstractInsnNode n4 = nextReal(n3); // asLong
                AbstractInsnNode n5 = nextReal(n4); // map.get
                if (nxt instanceof VarInsnNode st && st.getOpcode() == ASTORE && st.var == 9
                    && isMethodCall(n4, INVOKEVIRTUAL, BP, "asLong", "()J")
                    && isMethodCall(n5, INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;")) {
                    relStart = prevReal(prevReal(n)); // aload 3 before aload 6; invokevirtual relative
                    break;
                }
            }
        }
        require(relStart != null, "AirPocketScanner scan relative+get pattern missing");
        if (check) return new byte[0];

        // Replace 3x (i2d; aload 0; getfield faceCounter; i2d; ddiv) -> invokestatic oalgo$safeDiv(II)D
        for (AbstractInsnNode n : runM.instructions.toArray()) {
            if (n instanceof InsnNode i && i.getOpcode() == DDIV) {
                AbstractInsnNode i2dB = prevReal(i);
                AbstractInsnNode gfFc = prevReal(i2dB);
                AbstractInsnNode al0 = prevReal(gfFc);
                AbstractInsnNode i2dA = prevReal(al0);
                if (i2dB != null && i2dB.getOpcode() == I2D
                    && isField(gfFc, GETFIELD, APS, "faceCounter")
                    && i2dA != null && i2dA.getOpcode() == I2D) {
                    runM.instructions.remove(i2dA);
                    runM.instructions.remove(i2dB);
                    runM.instructions.set(i, new MethodInsnNode(INVOKESTATIC, APS, "oalgo$safeDiv", "(II)D", false));
                }
            }
        }

        // Replace scan() neighbor lookup block:
        //   aload 3; aload 6; relative; astore 9;
        //   aload 8; aload 9; asLong; get; checkcast BPI; astore 10;
        //   aload 10; ifnull L_miss; aload 10; aload 6; getOpposite; add; goto L_after;
        //   L_miss: new BPI; dup; aload 9; aload 6; getOpposite; <init>; astore 10; aload 8; aload 10; asLong; aload 10; put; pop;
        // With helper oalgo$addOrEnqueue(Long2ObjectMap map, BlockPosInspection pos, Direction dir)Z (returns true if new!)
        AbstractInsnNode a3 = relStart;
        AbstractInsnNode a6 = nextReal(a3);
        AbstractInsnNode rel = nextReal(a6);
        AbstractInsnNode st9 = nextReal(rel);
        AbstractInsnNode al8 = nextReal(st9);
        AbstractInsnNode al9 = nextReal(al8);
        AbstractInsnNode asL = nextReal(al9);
        AbstractInsnNode mget = nextReal(asL);
        AbstractInsnNode cc = nextReal(mget);
        AbstractInsnNode st10 = nextReal(cc);
        AbstractInsnNode ld10 = nextReal(st10);
        AbstractInsnNode ifnull = nextReal(ld10);
        require(ifnull instanceof JumpInsnNode && ifnull.getOpcode() == IFNULL, "AirPocketScanner ifnull missing");
        JumpInsnNode jNull = (JumpInsnNode) ifnull;
        // Find the `goto L_after` just before jNull.label
        AbstractInsnNode gotoAfter = prevReal(jNull.label);
        require(gotoAfter instanceof JumpInsnNode && gotoAfter.getOpcode() == GOTO, "AirPocketScanner gotoAfter missing");
        JumpInsnNode jGoto = (JumpInsnNode) gotoAfter;
        LabelNode afterLabel = jGoto.label;
        // Replace entire block [a3 .. afterLabel) with call to oalgo$enqueueNeighbor(map, pos, dir)
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 8));
        call.add(new VarInsnNode(ALOAD, 3));
        call.add(new VarInsnNode(ALOAD, 6));
        call.add(new MethodInsnNode(INVOKESTATIC, APS, "oalgo$enqueueNeighbor",
            "(Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;L" + APS_BPI + ";L" + DIR + ";)V", false));
        call.add(new JumpInsnNode(GOTO, afterLabel));
        AbstractInsnNode cur = a3;
        while (cur != afterLabel) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode)) {
                scanM.instructions.remove(cur);
            }
            cur = nxt;
        }
        scanM.instructions.insertBefore(a3 == null ? afterLabel : afterLabel, call);

        // Wait: removing instructions between a3 and afterLabel kept LabelNodes inside dead range - clean dangling frames?
        // Easier: remove FrameNodes inside dead range too! Wait: above already skipped LabelNode only, so FrameNodes were removed.
        // Fix up exception table? scan() has no try-catch. Check!
        require(scanM.tryCatchBlocks.isEmpty(), "AirPocketScanner.scan has unexpected try-catch");
        // Also remove any orphaned LabelNodes from dead block? Not strictly required, but let's double check frames:
        // afterLabel's FrameNode is intact (still at afterLabel), wait: local 9/10 at afterLabel might be referenced in afterLabel's FrameNode as TOP or BlockPos/BPI.
        // Look at scan() BCI 486: afterLabel just does `this.totalSize += 1; iinc 5, 1; goto 309;` — check frame at afterLabel!
        for (AbstractInsnNode fn = afterLabel; fn != null; fn = fn.getNext()) {
            if (fn instanceof FrameNode f) {
                f.local = new ArrayList<>(Arrays.asList(
                    APS, LVL, INTEGER, APS_BPI, BS, INTEGER, DIR, DIR + "$Axis",
                    "it/unimi/dsi/fastutil/longs/Long2ObjectMap"));
                f.type = F_NEW;
                break;
            }
            if (fn.getOpcode() >= 0) break;
        }

        // Helper oalgo$safeDiv(int, int)D
        MethodNode sd = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeDiv", "(II)D", null, null);
        InsnList sdi = sd.instructions;
        LabelNode lNz = new LabelNode();
        sdi.add(new VarInsnNode(ILOAD, 1));
        sdi.add(new JumpInsnNode(IFNE, lNz));
        sdi.add(new InsnNode(DCONST_0));
        sdi.add(new InsnNode(DRETURN));
        sdi.add(lNz);
        sdi.add(new FrameNode(F_NEW, 2, new Object[]{INTEGER, INTEGER}, 0, new Object[]{}));
        sdi.add(new VarInsnNode(ILOAD, 0));
        sdi.add(new InsnNode(I2D));
        sdi.add(new VarInsnNode(ILOAD, 1));
        sdi.add(new InsnNode(I2D));
        sdi.add(new InsnNode(DDIV));
        sdi.add(new InsnNode(DRETURN));
        cn.methods.add(sd);

        // Helper oalgo$enqueueNeighbor(Long2ObjectMap, BlockPosInspection, Direction)V
        MethodNode en = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$enqueueNeighbor",
            "(Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;L" + APS_BPI + ";L" + DIR + ";)V", null, null);
        InsnList eni = en.instructions;
        LabelNode lMiss = new LabelNode();
        eni.add(new VarInsnNode(ALOAD, 1));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, APS_BPI, "getX", "()I", false));
        eni.add(new VarInsnNode(ALOAD, 2));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "getStepX", "()I", false));
        eni.add(new InsnNode(IADD));
        eni.add(new VarInsnNode(ISTORE, 3));
        eni.add(new VarInsnNode(ALOAD, 1));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, APS_BPI, "getY", "()I", false));
        eni.add(new VarInsnNode(ALOAD, 2));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "getStepY", "()I", false));
        eni.add(new InsnNode(IADD));
        eni.add(new VarInsnNode(ISTORE, 4));
        eni.add(new VarInsnNode(ALOAD, 1));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, APS_BPI, "getZ", "()I", false));
        eni.add(new VarInsnNode(ALOAD, 2));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "getStepZ", "()I", false));
        eni.add(new InsnNode(IADD));
        eni.add(new VarInsnNode(ISTORE, 5));
        eni.add(new VarInsnNode(ILOAD, 3));
        eni.add(new VarInsnNode(ILOAD, 4));
        eni.add(new VarInsnNode(ILOAD, 5));
        eni.add(new MethodInsnNode(INVOKESTATIC, BP, "asLong", "(III)J", false));
        eni.add(new VarInsnNode(LSTORE, 6));
        eni.add(new VarInsnNode(ALOAD, 0));
        eni.add(new VarInsnNode(LLOAD, 6));
        eni.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;", true));
        eni.add(new TypeInsnNode(CHECKCAST, APS_BPI));
        eni.add(new VarInsnNode(ASTORE, 8));
        eni.add(new VarInsnNode(ALOAD, 8));
        eni.add(new JumpInsnNode(IFNULL, lMiss));
        eni.add(new VarInsnNode(ALOAD, 8));
        eni.add(new VarInsnNode(ALOAD, 2));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "getOpposite", "()L" + DIR + ";", false));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, APS_BPI, "add", "(L" + DIR + ";)V", false));
        eni.add(new InsnNode(RETURN));
        eni.add(lMiss);
        eni.add(new FrameNode(F_NEW, 8, new Object[]{
            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", APS_BPI, DIR, INTEGER, INTEGER, INTEGER, LONG, APS_BPI
        }, 0, new Object[]{}));
        eni.add(new TypeInsnNode(NEW, APS_BPI));
        eni.add(new InsnNode(DUP));
        eni.add(new TypeInsnNode(NEW, BP));
        eni.add(new InsnNode(DUP));
        eni.add(new VarInsnNode(ILOAD, 3));
        eni.add(new VarInsnNode(ILOAD, 4));
        eni.add(new VarInsnNode(ILOAD, 5));
        eni.add(new MethodInsnNode(INVOKESPECIAL, BP, "<init>", "(III)V", false));
        eni.add(new VarInsnNode(ALOAD, 2));
        eni.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "getOpposite", "()L" + DIR + ";", false));
        eni.add(new MethodInsnNode(INVOKESPECIAL, APS_BPI, "<init>", "(L" + BP + ";L" + DIR + ";)V", false));
        eni.add(new VarInsnNode(ASTORE, 8));
        eni.add(new VarInsnNode(ALOAD, 0));
        eni.add(new VarInsnNode(LLOAD, 6));
        eni.add(new VarInsnNode(ALOAD, 8));
        eni.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "put", "(JLjava/lang/Object;)Ljava/lang/Object;", true));
        eni.add(new InsnNode(POP));
        eni.add(new InsnNode(RETURN));
        cn.methods.add(en);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 3. AmbientSounds: AmbientSoundEngine.tick (lazy Double2DoubleRBTreeMap)
    // =========================================================================
    static byte[] patchAmbientSoundEngine(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "tick", "(Lteam/creative/ambientsounds/environment/AmbientEnvironment;)V");

        TypeInsnNode newMap = null;
        MethodInsnNode mergeCall = null;
        MethodInsnNode isEmptyCall = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW
                && "it/unimi/dsi/fastutil/doubles/Double2DoubleRBTreeMap".equals(ti.desc)) {
                newMap = ti;
            } else if (isMethodCall(n, INVOKEINTERFACE, "it/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap", "mergeDouble", null)) {
                mergeCall = (MethodInsnNode) n;
            } else if (isMethodCall(n, INVOKEINTERFACE, "it/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap", "isEmpty", "()Z")) {
                isEmptyCall = (MethodInsnNode) n;
            }
        }
        require(newMap != null && mergeCall != null && isEmptyCall != null, "AmbientSoundEngine.tick mute map pattern missing");
        if (check) return new byte[0];

        // Replace `new Double2DoubleRBTreeMap; dup; getstatic OPPOSITE_COMPARATOR; <init>; astore 3` with `aconst_null; astore 3`
        AbstractInsnNode dup = nextReal(newMap);
        AbstractInsnNode gsComp = nextReal(dup);
        AbstractInsnNode init = nextReal(gsComp);
        AbstractInsnNode st3 = nextReal(init);
        require(st3 instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 3, "AmbientSoundEngine astore 3 mismatch");
        mn.instructions.set(newMap, new InsnNode(ACONST_NULL));
        mn.instructions.remove(dup);
        mn.instructions.remove(gsComp);
        mn.instructions.remove(init);

        // Before mergeDouble, ensure local 3 is non-null: `aload 3; invokestatic oalgo$ensureMuteMap(...)`
        AbstractInsnNode al3BeforeMerge = prevReal(mergeCall);
        // Walk back to `aload 3`
        while (al3BeforeMerge != null && !(al3BeforeMerge instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 3)) {
            al3BeforeMerge = prevReal(al3BeforeMerge);
        }
        require(al3BeforeMerge != null, "AmbientSoundEngine aload 3 before merge missing");
        InsnList ensure = new InsnList();
        ensure.add(new MethodInsnNode(INVOKESTATIC, ASE, "oalgo$ensureMuteMap",
            "(Lit/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap;)Lit/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap;", false));
        ensure.add(new InsnNode(DUP));
        ensure.add(new VarInsnNode(ASTORE, 3));
        mn.instructions.insert(al3BeforeMerge, ensure);

        // Replace `aload 3; invokeinterface isEmpty()Z; ifeq L_nonEmpty` with `invokestatic oalgo$isMuteEmpty(...)Z; ifeq L_nonEmpty`
        mn.instructions.set(isEmptyCall, new MethodInsnNode(INVOKESTATIC, ASE, "oalgo$isMuteEmpty",
            "(Lit/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap;)Z", false));

        // Update any FrameNode in tick() where local[3] might be RBTreeMap -> Double2DoubleSortedMap (accepts null too!)
        // Wait: BasicVerifier allows null for any reference type, so RBTreeMap is fine OR change to interface.
        // Safer: change RBTreeMap frame slots to Double2DoubleSortedMap (exact superinterface of RBTreeMap and null).
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FrameNode fn && fn.local != null) {
                for (int i = 0; i < fn.local.size(); i++) {
                    if ("it/unimi/dsi/fastutil/doubles/Double2DoubleRBTreeMap".equals(fn.local.get(i))) {
                        fn.local.set(i, "it/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap");
                    }
                }
            }
        }

        // Helpers
        MethodNode em = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$ensureMuteMap",
            "(Lit/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap;)Lit/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap;", null, null);
        LabelNode lHas = new LabelNode();
        em.instructions.add(new VarInsnNode(ALOAD, 0));
        em.instructions.add(new JumpInsnNode(IFNONNULL, lHas));
        em.instructions.add(new TypeInsnNode(NEW, "it/unimi/dsi/fastutil/doubles/Double2DoubleRBTreeMap"));
        em.instructions.add(new InsnNode(DUP));
        em.instructions.add(new FieldInsnNode(GETSTATIC, "it/unimi/dsi/fastutil/doubles/DoubleComparators", "OPPOSITE_COMPARATOR",
            "Lit/unimi/dsi/fastutil/doubles/DoubleComparator;"));
        em.instructions.add(new MethodInsnNode(INVOKESPECIAL, "it/unimi/dsi/fastutil/doubles/Double2DoubleRBTreeMap", "<init>",
            "(Ljava/util/Comparator;)V", false));
        em.instructions.add(new InsnNode(ARETURN));
        em.instructions.add(lHas);
        em.instructions.add(new FrameNode(F_NEW, 1, new Object[]{"it/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap"}, 0, new Object[]{}));
        em.instructions.add(new VarInsnNode(ALOAD, 0));
        em.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(em);

        MethodNode ie = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$isMuteEmpty",
            "(Lit/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap;)Z", null, null);
        LabelNode lCheck = new LabelNode();
        ie.instructions.add(new VarInsnNode(ALOAD, 0));
        ie.instructions.add(new JumpInsnNode(IFNONNULL, lCheck));
        ie.instructions.add(new InsnNode(ICONST_1));
        ie.instructions.add(new InsnNode(IRETURN));
        ie.instructions.add(lCheck);
        ie.instructions.add(new FrameNode(F_NEW, 1, new Object[]{"it/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap"}, 0, new Object[]{}));
        ie.instructions.add(new VarInsnNode(ALOAD, 0));
        ie.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/doubles/Double2DoubleSortedMap", "isEmpty", "()Z", true));
        ie.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(ie);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 4. AmbientSounds: BiomeEnvironment$BiomeArea (immutable pos + safe unwrapKey)
    // =========================================================================
    static byte[] patchBiomeArea(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode init = reqMethod(cn, "<init>", "(Lnet/minecraft/core/Holder;L" + BP + ";)V");
        boolean foundUnwrap = false;
        boolean foundPosPut = false;
        for (AbstractInsnNode n : init.instructions.toArray()) {
            if (isMethodCall(n, INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")) foundUnwrap = true;
            if (isField(n, PUTFIELD, BIOME_AREA, "pos")) foundPosPut = true;
        }
        require(foundUnwrap && foundPosPut, "BiomeArea.<init> pattern missing");
        if (check) return new byte[0];

        for (AbstractInsnNode n : init.instructions.toArray()) {
            if (isMethodCall(n, INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;")) {
                AbstractInsnNode g = nextReal(n);
                AbstractInsnNode cc = nextReal(g);
                AbstractInsnNode idm = nextReal(cc);
                require(isMethodCall(g, INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")
                    && isMethodCall(idm, INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()L" + ID + ";"),
                    "BiomeArea unwrapKey chain mismatch");
                init.instructions.set(n, new MethodInsnNode(INVOKESTATIC, BIOME_AREA, "oalgo$safeBiomeId",
                    "(Lnet/minecraft/core/Holder;)L" + ID + ";", false));
                init.instructions.remove(g);
                init.instructions.remove(cc);
                init.instructions.remove(idm);
            } else if (isField(n, PUTFIELD, BIOME_AREA, "pos")) {
                init.instructions.insertBefore(n, new MethodInsnNode(INVOKEVIRTUAL, BP, "immutable", "()L" + BP + ";", false));
            }
        }

        MethodNode sid = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeBiomeId",
            "(Lnet/minecraft/core/Holder;)L" + ID + ";", null, null);
        LabelNode lEmpty = new LabelNode();
        sid.instructions.add(new VarInsnNode(ALOAD, 0));
        sid.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        sid.instructions.add(new VarInsnNode(ASTORE, 1));
        sid.instructions.add(new VarInsnNode(ALOAD, 1));
        sid.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        sid.instructions.add(new JumpInsnNode(IFEQ, lEmpty));
        sid.instructions.add(new VarInsnNode(ALOAD, 1));
        sid.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        sid.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/resources/ResourceKey"));
        sid.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()L" + ID + ";", false));
        sid.instructions.add(new InsnNode(ARETURN));
        sid.instructions.add(lEmpty);
        sid.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"net/minecraft/core/Holder", "java/util/Optional"}, 0, new Object[]{}));
        sid.instructions.add(new LdcInsnNode("ambientsounds"));
        sid.instructions.add(new LdcInsnNode("unknown"));
        sid.instructions.add(new MethodInsnNode(INVOKESTATIC, ID, "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
        sid.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(sid);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 5. CreativeCore: ScissorStackMixin (reuse empty Object[0])
    // =========================================================================
    static byte[] patchScissorStackMixin(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "peek",
            "(Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/client/gui/navigation/ScreenRectangle;");
        boolean found = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == ANEWARRAY && "java/lang/Object".equals(ti.desc)) {
                AbstractInsnNode prev = prevReal(ti);
                if (prev != null && prev.getOpcode() == ICONST_0) { found = true; break; }
            }
        }
        require(found, "ScissorStackMixin.peek new Object[0] missing");
        if (check) return new byte[0];

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$EMPTY", "[Ljava/lang/Object;", null, null));
        InsnList cl = new InsnList();
        cl.add(new InsnNode(ICONST_0));
        cl.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        cl.add(new FieldInsnNode(PUTSTATIC, SCISSOR, "oalgo$EMPTY", "[Ljava/lang/Object;"));
        appendClinit(cn, cl);
        replaceObjectArrayAllocWithEmpty(mn, SCISSOR, "oalgo$EMPTY");
        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 6. VoiceChat: SoundManager (ALC_MAX_AUXILIARY_SENDS = 4)
    // =========================================================================
    static byte[] patchVoiceChatSoundManager(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "create", "(Ljava/lang/String;)L" + VC_SM + ";");
        MethodInsnNode call = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (isMethodCall(n, INVOKESTATIC, "org/lwjgl/openal/ALC11", "alcCreateContext", "(JLjava/nio/IntBuffer;)J")) {
                call = (MethodInsnNode) n;
                break;
            }
        }
        require(call != null, "SoundManager.create alcCreateContext missing");
        if (check) return new byte[0];

        mn.instructions.set(call, new MethodInsnNode(INVOKESTATIC, VC_SM, "oalgo$createContext", "(JLjava/nio/IntBuffer;)J", false));

        // private static long oalgo$createContext(long device, IntBuffer ignored)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$createContext", "(JLjava/nio/IntBuffer;)J", null, null);
        InsnList il = h.instructions;
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterClose = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lSuppCatch = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/system/MemoryStack", "stackPush", "()Lorg/lwjgl/system/MemoryStack;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lTryS);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "org/lwjgl/system/MemoryStack", "mallocInt", "(I)Ljava/nio/IntBuffer;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new LdcInsnNode(Integer.valueOf(131075))); // ALC_MAX_AUXILIARY_SENDS
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/IntBuffer", "put", "(I)Ljava/nio/IntBuffer;", false));
        il.add(new InsnNode(ICONST_4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/IntBuffer", "put", "(I)Ljava/nio/IntBuffer;", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/IntBuffer", "put", "(I)Ljava/nio/IntBuffer;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/nio/IntBuffer", "flip", "()Ljava/nio/IntBuffer;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/ALC11", "alcCreateContext", "(JLjava/nio/IntBuffer;)J", false));
        il.add(new VarInsnNode(LSTORE, 5));
        il.add(lTryE);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "org/lwjgl/system/MemoryStack", "close", "()V", false));
        il.add(lEnd);
        il.add(new FrameNode(F_NEW, 5, new Object[]{LONG, "java/nio/IntBuffer", "org/lwjgl/system/MemoryStack", "java/nio/IntBuffer", LONG}, 0, new Object[]{}));
        il.add(new VarInsnNode(LLOAD, 5));
        il.add(new InsnNode(LRETURN));

        il.add(lCatch);
        il.add(new FrameNode(F_NEW, 3, new Object[]{LONG, "java/nio/IntBuffer", "org/lwjgl/system/MemoryStack"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lRethrow));
        il.add(lAfterClose);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "org/lwjgl/system/MemoryStack", "close", "()V", false));
        LabelNode lCloseEnd = new LabelNode();
        il.add(lCloseEnd);
        il.add(new JumpInsnNode(GOTO, lRethrow));
        il.add(lSuppCatch);
        il.add(new FrameNode(F_NEW, 4, new Object[]{LONG, "java/nio/IntBuffer", "org/lwjgl/system/MemoryStack", "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        il.add(lRethrow);
        il.add(new FrameNode(F_NEW, 4, new Object[]{LONG, "java/nio/IntBuffer", "org/lwjgl/system/MemoryStack", "java/lang/Throwable"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ATHROW));
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
        h.tryCatchBlocks.add(new TryCatchBlockNode(lAfterClose, lCloseEnd, lSuppCatch, "java/lang/Throwable"));
        cn.methods.add(h);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 7. VoiceChat: SoundPhysics (per-context EFX + raycast clamp + caches + guards)
    // =========================================================================
    static void addEfxAccessors(ClassNode cn) {
        // int[14]: 0=maxAuxSends, 1..4=auxFXSlot0..3, 5..8=reverb0..3, 9=directFilter0, 10..13=sendFilter0..3
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$primaryCtx", "J", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$primaryEfx", "[I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$efxByCtx", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$sphereDirs", "[L" + VEC3 + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$sphereRayCount", "I", null, null));

        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, SP, "oalgo$efxByCtx", "Ljava/util/concurrent/ConcurrentHashMap;"));
        appendClinit(cn, cl);

        // private static int[] oalgo$getEfx()
        MethodNode ge = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getEfx", "()[I", null, null);
        LabelNode lSlow = new LabelNode();
        ge.instructions.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/ALC10", "alcGetCurrentContext", "()J", false));
        ge.instructions.add(new VarInsnNode(LSTORE, 0));
        ge.instructions.add(new VarInsnNode(LLOAD, 0));
        ge.instructions.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$primaryCtx", "J"));
        ge.instructions.add(new InsnNode(LCMP));
        ge.instructions.add(new JumpInsnNode(IFNE, lSlow));
        ge.instructions.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$primaryEfx", "[I"));
        ge.instructions.add(new VarInsnNode(ASTORE, 2));
        ge.instructions.add(new VarInsnNode(ALOAD, 2));
        ge.instructions.add(new JumpInsnNode(IFNULL, lSlow));
        ge.instructions.add(new VarInsnNode(ALOAD, 2));
        ge.instructions.add(new InsnNode(ARETURN));
        ge.instructions.add(lSlow);
        ge.instructions.add(new FrameNode(F_NEW, 1, new Object[]{LONG}, 0, new Object[]{}));
        ge.instructions.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$efxByCtx", "Ljava/util/concurrent/ConcurrentHashMap;"));
        ge.instructions.add(new VarInsnNode(LLOAD, 0));
        ge.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        ge.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ge.instructions.add(new TypeInsnNode(CHECKCAST, "[I"));
        ge.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(ge);

        // private static void oalgo$putEfx(long ctx, int[] efx)
        MethodNode pe = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$putEfx", "(J[I)V", null, null);
        LabelNode lNotFirst = new LabelNode();
        pe.instructions.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$efxByCtx", "Ljava/util/concurrent/ConcurrentHashMap;"));
        pe.instructions.add(new VarInsnNode(LLOAD, 0));
        pe.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        pe.instructions.add(new VarInsnNode(ALOAD, 2));
        pe.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        pe.instructions.add(new InsnNode(POP));
        pe.instructions.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$primaryCtx", "J"));
        pe.instructions.add(new InsnNode(LCONST_0));
        pe.instructions.add(new InsnNode(LCMP));
        pe.instructions.add(new JumpInsnNode(IFNE, lNotFirst));
        pe.instructions.add(new VarInsnNode(LLOAD, 0));
        pe.instructions.add(new FieldInsnNode(PUTSTATIC, SP, "oalgo$primaryCtx", "J"));
        pe.instructions.add(new VarInsnNode(ALOAD, 2));
        pe.instructions.add(new FieldInsnNode(PUTSTATIC, SP, "oalgo$primaryEfx", "[I"));
        pe.instructions.add(lNotFirst);
        pe.instructions.add(new FrameNode(F_NEW, 2, new Object[]{LONG, "[I"}, 0, new Object[]{}));
        pe.instructions.add(new InsnNode(RETURN));
        cn.methods.add(pe);

        // private static Vec3[] oalgo$getSphereDirs(int rayCount)
        MethodNode sd = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$getSphereDirs", "(I)[L" + VEC3 + ";", null, null);
        InsnList sdi = sd.instructions;
        LabelNode lBuild = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        sdi.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$sphereDirs", "[L" + VEC3 + ";"));
        sdi.add(new VarInsnNode(ASTORE, 1));
        sdi.add(new VarInsnNode(ALOAD, 1));
        sdi.add(new JumpInsnNode(IFNULL, lBuild));
        sdi.add(new FieldInsnNode(GETSTATIC, SP, "oalgo$sphereRayCount", "I"));
        sdi.add(new VarInsnNode(ILOAD, 0));
        sdi.add(new JumpInsnNode(IF_ICMPNE, lBuild));
        sdi.add(new VarInsnNode(ALOAD, 1));
        sdi.add(new InsnNode(ARETURN));
        sdi.add(lBuild);
        sdi.add(new FrameNode(F_NEW, 2, new Object[]{INTEGER, "[L" + VEC3 + ";"}, 0, new Object[]{}));
        sdi.add(new VarInsnNode(ILOAD, 0));
        sdi.add(new TypeInsnNode(ANEWARRAY, VEC3));
        sdi.add(new VarInsnNode(ASTORE, 1));
        sdi.add(new InsnNode(ICONST_0));
        sdi.add(new VarInsnNode(ISTORE, 2));
        sdi.add(lLoop);
        sdi.add(new FrameNode(F_NEW, 3, new Object[]{INTEGER, "[L" + VEC3 + ";", INTEGER}, 0, new Object[]{}));
        sdi.add(new VarInsnNode(ILOAD, 2));
        sdi.add(new VarInsnNode(ILOAD, 0));
        sdi.add(new JumpInsnNode(IF_ICMPGE, lDone));
        // fi = (float) i / (float) rayCount; phi = 10.166408f * i; lat = asin(fi * 2f - 1f)
        sdi.add(new VarInsnNode(ILOAD, 2));
        sdi.add(new InsnNode(I2F));
        sdi.add(new VarInsnNode(ILOAD, 0));
        sdi.add(new InsnNode(I2F));
        sdi.add(new InsnNode(FDIV));
        sdi.add(new VarInsnNode(FSTORE, 3));
        sdi.add(new LdcInsnNode(Float.valueOf(10.166408f)));
        sdi.add(new VarInsnNode(ILOAD, 2));
        sdi.add(new InsnNode(I2F));
        sdi.add(new InsnNode(FMUL));
        sdi.add(new VarInsnNode(FSTORE, 4));
        sdi.add(new VarInsnNode(FLOAD, 3));
        sdi.add(new InsnNode(FCONST_2));
        sdi.add(new InsnNode(FMUL));
        sdi.add(new InsnNode(FCONST_1));
        sdi.add(new InsnNode(FSUB));
        sdi.add(new InsnNode(F2D));
        sdi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "asin", "(D)D", false));
        sdi.add(new InsnNode(D2F));
        sdi.add(new VarInsnNode(FSTORE, 5));
        sdi.add(new VarInsnNode(ALOAD, 1));
        sdi.add(new VarInsnNode(ILOAD, 2));
        sdi.add(new TypeInsnNode(NEW, VEC3));
        sdi.add(new InsnNode(DUP));
        sdi.add(new VarInsnNode(FLOAD, 5));
        sdi.add(new InsnNode(F2D));
        sdi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "cos", "(D)D", false));
        sdi.add(new VarInsnNode(FLOAD, 4));
        sdi.add(new InsnNode(F2D));
        sdi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "cos", "(D)D", false));
        sdi.add(new InsnNode(DMUL));
        sdi.add(new VarInsnNode(FLOAD, 5));
        sdi.add(new InsnNode(F2D));
        sdi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "cos", "(D)D", false));
        sdi.add(new VarInsnNode(FLOAD, 4));
        sdi.add(new InsnNode(F2D));
        sdi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sin", "(D)D", false));
        sdi.add(new InsnNode(DMUL));
        sdi.add(new VarInsnNode(FLOAD, 5));
        sdi.add(new InsnNode(F2D));
        sdi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sin", "(D)D", false));
        sdi.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        sdi.add(new InsnNode(AASTORE));
        sdi.add(new IincInsnNode(2, 1));
        sdi.add(new JumpInsnNode(GOTO, lLoop));
        sdi.add(lDone);
        sdi.add(new FrameNode(F_NEW, 3, new Object[]{INTEGER, "[L" + VEC3 + ";", INTEGER}, 0, new Object[]{}));
        sdi.add(new VarInsnNode(ALOAD, 1));
        sdi.add(new FieldInsnNode(PUTSTATIC, SP, "oalgo$sphereDirs", "[L" + VEC3 + ";"));
        sdi.add(new VarInsnNode(ILOAD, 0));
        sdi.add(new FieldInsnNode(PUTSTATIC, SP, "oalgo$sphereRayCount", "I"));
        sdi.add(new VarInsnNode(ALOAD, 1));
        sdi.add(new InsnNode(ARETURN));
        cn.methods.add(sd);

        // private static Vec3 oalgo$clampToClone(ClientLevelProxy proxy, Vec3 start, Vec3 end)
        MethodNode cc = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$clampToClone",
            "(L" + CLP + ";L" + VEC3 + ";L" + VEC3 + ";)L" + VEC3 + ";", null, null);
        InsnList ci = cc.instructions;
        LabelNode lRetEnd = new LabelNode();
        LabelNode lCheckX = new LabelNode();
        LabelNode lXDone = new LabelNode();
        LabelNode lCheckY = new LabelNode();
        LabelNode lYDone = new LabelNode();
        LabelNode lCheckZ = new LabelNode();
        LabelNode lZDone = new LabelNode();
        LabelNode lRetScaled = new LabelNode();
        LabelNode lXNeg = new LabelNode();
        LabelNode lYNeg = new LabelNode();
        LabelNode lZNeg = new LabelNode();
        // Skip clamping if renderSoundBounces enabled or !(proxy instanceof ClonedClientLevel)
        ci.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$renderSoundBounces", "()Z", false));
        ci.add(new JumpInsnNode(IFNE, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new TypeInsnNode(INSTANCEOF, CCL));
        ci.add(new JumpInsnNode(IFEQ, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new TypeInsnNode(CHECKCAST, CCL));
        ci.add(new VarInsnNode(ASTORE, 3));
        // dx = end.x - start.x; dy = ...; dz = ...; tExit = 1.0
        ci.add(new VarInsnNode(ALOAD, 2));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DSTORE, 4));
        ci.add(new VarInsnNode(ALOAD, 2));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DSTORE, 6));
        ci.add(new VarInsnNode(ALOAD, 2));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DSTORE, 8));
        ci.add(new InsnNode(DCONST_1));
        ci.add(new VarInsnNode(DSTORE, 10)); // tExit
        // Only clamp exit plane if start is inside [min, max] on all 3 axes; otherwise keep end (safe!).
        // Check start.x >= minX && start.x <= maxX && start.y >= minY && start.y <= maxY && start.z >= minZ && start.z <= maxZ
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMinX", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFLT, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMaxX", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new InsnNode(DCMPG));
        ci.add(new JumpInsnNode(IFGT, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "getMinY", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFLT, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMaxY", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new InsnNode(DCMPG));
        ci.add(new JumpInsnNode(IFGT, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMinZ", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFLT, lRetEnd));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMaxZ", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new InsnNode(DCMPG));
        ci.add(new JumpInsnNode(IFGT, lRetEnd));

        Object[] fClamp = new Object[]{CLP, VEC3, VEC3, CCL, DOUBLE, DOUBLE, DOUBLE, DOUBLE};
        // X exit
        ci.add(lCheckX);
        ci.add(new VarInsnNode(DLOAD, 4));
        ci.add(new InsnNode(DCONST_0));
        ci.add(new InsnNode(DCMPG));
        ci.add(new JumpInsnNode(IFLE, lXNeg));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMaxX", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DLOAD, 4));
        ci.add(new InsnNode(DDIV));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(new JumpInsnNode(GOTO, lXDone));
        ci.add(lXNeg);
        ci.add(new FrameNode(F_NEW, fClamp.length, fClamp, 0, new Object[]{}));
        ci.add(new VarInsnNode(DLOAD, 4));
        ci.add(new InsnNode(DCONST_0));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFGE, lXDone));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMinX", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DLOAD, 4));
        ci.add(new InsnNode(DDIV));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(lXDone);
        ci.add(new FrameNode(F_NEW, fClamp.length, fClamp, 0, new Object[]{}));
        // Y exit
        ci.add(lCheckY);
        ci.add(new VarInsnNode(DLOAD, 6));
        ci.add(new InsnNode(DCONST_0));
        ci.add(new InsnNode(DCMPG));
        ci.add(new JumpInsnNode(IFLE, lYNeg));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMaxY", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DLOAD, 6));
        ci.add(new InsnNode(DDIV));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(new JumpInsnNode(GOTO, lYDone));
        ci.add(lYNeg);
        ci.add(new FrameNode(F_NEW, fClamp.length, fClamp, 0, new Object[]{}));
        ci.add(new VarInsnNode(DLOAD, 6));
        ci.add(new InsnNode(DCONST_0));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFGE, lYDone));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "getMinY", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DLOAD, 6));
        ci.add(new InsnNode(DDIV));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(lYDone);
        ci.add(new FrameNode(F_NEW, fClamp.length, fClamp, 0, new Object[]{}));
        // Z exit
        ci.add(lCheckZ);
        ci.add(new VarInsnNode(DLOAD, 8));
        ci.add(new InsnNode(DCONST_0));
        ci.add(new InsnNode(DCMPG));
        ci.add(new JumpInsnNode(IFLE, lZNeg));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMaxZ", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DLOAD, 8));
        ci.add(new InsnNode(DDIV));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(new JumpInsnNode(GOTO, lZDone));
        ci.add(lZNeg);
        ci.add(new FrameNode(F_NEW, fClamp.length, fClamp, 0, new Object[]{}));
        ci.add(new VarInsnNode(DLOAD, 8));
        ci.add(new InsnNode(DCONST_0));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFGE, lZDone));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new VarInsnNode(ALOAD, 3));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "oalgo$getMinZ", "()I", false));
        ci.add(new InsnNode(I2D));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new InsnNode(DSUB));
        ci.add(new VarInsnNode(DLOAD, 8));
        ci.add(new InsnNode(DDIV));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(lZDone);
        ci.add(new FrameNode(F_NEW, fClamp.length, fClamp, 0, new Object[]{}));
        // If tExit >= 1.0 return end; else add small pad (1.001) clamped to 1.0 so boundary voxel is hit
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new InsnNode(DCONST_1));
        ci.add(new InsnNode(DCMPL));
        ci.add(new JumpInsnNode(IFGE, lRetEnd));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new LdcInsnNode(0.002d));
        ci.add(new InsnNode(DADD));
        ci.add(new InsnNode(DCONST_1));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        ci.add(new VarInsnNode(DSTORE, 10));
        ci.add(lRetScaled);
        ci.add(new TypeInsnNode(NEW, VEC3));
        ci.add(new InsnNode(DUP));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ci.add(new VarInsnNode(DLOAD, 4));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new InsnNode(DMUL));
        ci.add(new InsnNode(DADD));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ci.add(new VarInsnNode(DLOAD, 6));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new InsnNode(DMUL));
        ci.add(new InsnNode(DADD));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ci.add(new VarInsnNode(DLOAD, 8));
        ci.add(new VarInsnNode(DLOAD, 10));
        ci.add(new InsnNode(DMUL));
        ci.add(new InsnNode(DADD));
        ci.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        ci.add(new InsnNode(ARETURN));
        ci.add(lRetEnd);
        ci.add(new FrameNode(F_NEW, 3, new Object[]{CLP, VEC3, VEC3}, 0, new Object[]{}));
        ci.add(new VarInsnNode(ALOAD, 2));
        ci.add(new InsnNode(ARETURN));
        cn.methods.add(cc);

        // private static boolean oalgo$matchesBlockPattern(Identifier id) (exact match for .*block..*)
        MethodNode mb = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$matchesBlockPattern", "(L" + ID + ";)Z", null, null);
        LabelNode lPath = new LabelNode();
        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();
        mb.instructions.add(new VarInsnNode(ALOAD, 0));
        mb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getNamespace", "()Ljava/lang/String;", false));
        mb.instructions.add(new LdcInsnNode("block"));
        mb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        mb.instructions.add(new JumpInsnNode(IFEQ, lPath));
        mb.instructions.add(new InsnNode(ICONST_1));
        mb.instructions.add(new InsnNode(IRETURN));
        mb.instructions.add(lPath);
        mb.instructions.add(new FrameNode(F_NEW, 1, new Object[]{ID}, 0, new Object[]{}));
        mb.instructions.add(new VarInsnNode(ALOAD, 0));
        mb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
        mb.instructions.add(new VarInsnNode(ASTORE, 1));
        mb.instructions.add(new VarInsnNode(ALOAD, 1));
        mb.instructions.add(new LdcInsnNode("block"));
        mb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;)I", false));
        mb.instructions.add(new VarInsnNode(ISTORE, 2));
        mb.instructions.add(new VarInsnNode(ILOAD, 2));
        mb.instructions.add(new JumpInsnNode(IFLT, lFalse));
        mb.instructions.add(new VarInsnNode(ILOAD, 2));
        mb.instructions.add(new InsnNode(ICONST_5));
        mb.instructions.add(new InsnNode(IADD));
        mb.instructions.add(new VarInsnNode(ALOAD, 1));
        mb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        mb.instructions.add(new JumpInsnNode(IF_ICMPGE, lFalse));
        mb.instructions.add(lTrue);
        mb.instructions.add(new InsnNode(ICONST_1));
        mb.instructions.add(new InsnNode(IRETURN));
        mb.instructions.add(lFalse);
        mb.instructions.add(new FrameNode(F_NEW, 3, new Object[]{ID, "java/lang/String", INTEGER}, 0, new Object[]{}));
        mb.instructions.add(new InsnNode(ICONST_0));
        mb.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mb);

        // private static void oalgo$logALErrorIfDebug(String msg)
        MethodNode lae = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$logALErrorIfDebug", "(Ljava/lang/String;)V", null, null);
        LabelNode lSkip = new LabelNode();
        lae.instructions.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$debugLogging", "()Z", false));
        lae.instructions.add(new JumpInsnNode(IFEQ, lSkip));
        lae.instructions.add(new VarInsnNode(ALOAD, 0));
        lae.instructions.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "logALError", "(Ljava/lang/String;)V", false));
        lae.instructions.add(lSkip);
        lae.instructions.add(new FrameNode(F_NEW, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        lae.instructions.add(new InsnNode(RETURN));
        cn.methods.add(lae);

        // private static void oalgo$logMaxOcclusion(int steps)
        MethodNode lmo = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$logMaxOcclusion", "(I)V", null, null);
        LabelNode lSkipO = new LabelNode();
        lmo.instructions.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$occlusionLogging", "()Z", false));
        lmo.instructions.add(new JumpInsnNode(IFEQ, lSkipO));
        lmo.instructions.add(new LdcInsnNode("Max occlusion reached after {} steps"));
        lmo.instructions.add(new InsnNode(ICONST_1));
        lmo.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        lmo.instructions.add(new InsnNode(DUP));
        lmo.instructions.add(new InsnNode(ICONST_0));
        lmo.instructions.add(new VarInsnNode(ILOAD, 0));
        lmo.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        lmo.instructions.add(new InsnNode(AASTORE));
        lmo.instructions.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "logOcclusion", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        lmo.instructions.add(lSkipO);
        lmo.instructions.add(new FrameNode(F_NEW, 1, new Object[]{INTEGER}, 0, new Object[]{}));
        lmo.instructions.add(new InsnNode(RETURN));
        cn.methods.add(lmo);
    }

    static MethodNode buildSetupEFX() {
        // Exact per-context EFX setup: allocates only slots < maxAuxSends (slot0 if >=4, slot1 if >=3, slot2 if >=2, slot3 if >=1).
        MethodNode mn = new MethodNode(ACC_STATIC, "setupEFX", "()V", null, null);
        InsnList il = mn.instructions;
        LabelNode lHasEfx = new LabelNode();
        LabelNode lSlot1 = new LabelNode();
        LabelNode lSlot2 = new LabelNode();
        LabelNode lSlot3 = new LabelNode();
        LabelNode lFilters = new LabelNode();
        LabelNode lF1 = new LabelNode();
        LabelNode lF2 = new LabelNode();
        LabelNode lF3 = new LabelNode();
        LabelNode lSync = new LabelNode();
        // locals: 0=ctx(J), 2=dev(J), 4=efx(int[14])
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/ALC10", "alcGetCurrentContext", "()J", false));
        il.add(new VarInsnNode(LSTORE, 0));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/ALC10", "alcGetContextsDevice", "(J)J", false));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new LdcInsnNode("ALC_EXT_EFX"));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/ALC10", "alcIsExtensionPresent", "(JLjava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(IFNE, lHasEfx));
        il.add(new LdcInsnNode("EFX Extension not found on current device. Aborting."));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "error", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        il.add(new InsnNode(RETURN));

        il.add(lHasEfx);
        il.add(new FrameNode(F_NEW, 2, new Object[]{LONG, LONG}, 0, new Object[]{}));
        il.add(new LdcInsnNode("EFX Extension recognized"));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "log", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        il.add(new IntInsnNode(BIPUSH, 14));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new LdcInsnNode(Integer.valueOf(131075)));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/ALC10", "alcGetInteger", "(JI)I", false));
        il.add(new InsnNode(IASTORE));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IALOAD));
        il.add(new FieldInsnNode(PUTSTATIC, SP, "maxAuxSends", "I"));
        il.add(new LdcInsnNode("Max auxiliary sends: {}"));
        il.add(new InsnNode(ICONST_1));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "log", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));

        // Helper inline sequence for aux slots 0..3 gated on maxAuxSends >= (4 - i)
        LabelNode[] nextSlot = {lSlot1, lSlot2, lSlot3, lFilters};
        String[] slotFields = {"auxFXSlot0", "auxFXSlot1", "auxFXSlot2", "auxFXSlot3"};
        String[] revFields = {"reverb0", "reverb1", "reverb2", "reverb3"};
        String[] revErr = {
            "Failed creating reverb effect slot 0", "Failed creating reverb effect slot 1",
            "Failed creating reverb effect slot 2", "Failed creating reverb effect slot 3"
        };
        for (int i = 0; i < 4; i++) {
            if (i > 0) {
                il.add(nextSlot[i - 1]);
                il.add(new FrameNode(F_NEW, 3, new Object[]{LONG, LONG, "[I"}, 0, new Object[]{}));
            }
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_0 + (4 - i)));
            il.add(new JumpInsnNode(IF_ICMPLT, nextSlot[i]));
            // aux slot
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0 + (1 + i)));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alGenAuxiliaryEffectSlots", "()I", false));
            il.add(new InsnNode(DUP_X2));
            il.add(new InsnNode(IASTORE));
            il.add(new FieldInsnNode(PUTSTATIC, SP, slotFields[i], "I"));
            il.add(new LdcInsnNode("Aux slot {} created"));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0 + (1 + i)));
            il.add(new InsnNode(IALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "log", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0 + (1 + i)));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_3));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alAuxiliaryEffectSloti", "(III)V", false));
            // reverb effect
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new IntInsnNode(BIPUSH, 5 + i));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alGenEffects", "()I", false));
            il.add(new InsnNode(DUP_X2));
            il.add(new InsnNode(IASTORE));
            il.add(new FieldInsnNode(PUTSTATIC, SP, revFields[i], "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new IntInsnNode(BIPUSH, 5 + i));
            il.add(new InsnNode(IALOAD));
            il.add(new LdcInsnNode(Integer.valueOf(32769)));
            il.add(new LdcInsnNode(Integer.valueOf(32768)));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alEffecti", "(III)V", false));
            il.add(new LdcInsnNode(revErr[i]));
            il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "logALError", "(Ljava/lang/String;)V", false));
        }

        // directFilter0 + sendFilters gated on maxAuxSends
        il.add(lFilters);
        il.add(new FrameNode(F_NEW, 3, new Object[]{LONG, LONG, "[I"}, 0, new Object[]{}));
        il.add(new LdcInsnNode("Failed creating auxiliary effect slots"));
        il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "logALError", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alGenFilters", "()I", false));
        il.add(new InsnNode(DUP_X2));
        il.add(new InsnNode(IASTORE));
        il.add(new FieldInsnNode(PUTSTATIC, SP, "directFilter0", "I"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 9));
        il.add(new InsnNode(IALOAD));
        il.add(new LdcInsnNode(Integer.valueOf(32769)));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alFilteri", "(III)V", false));

        LabelNode[] nextF = {lF1, lF2, lF3, lSync};
        String[] sfFields = {"sendFilter0", "sendFilter1", "sendFilter2", "sendFilter3"};
        for (int i = 0; i < 4; i++) {
            if (i > 0) {
                il.add(nextF[i - 1]);
                il.add(new FrameNode(F_NEW, 3, new Object[]{LONG, LONG, "[I"}, 0, new Object[]{}));
            }
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_0 + (4 - i)));
            il.add(new JumpInsnNode(IF_ICMPLT, nextF[i]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new IntInsnNode(BIPUSH, 10 + i));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alGenFilters", "()I", false));
            il.add(new InsnNode(DUP_X2));
            il.add(new InsnNode(IASTORE));
            il.add(new FieldInsnNode(PUTSTATIC, SP, sfFields[i], "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new IntInsnNode(BIPUSH, 10 + i));
            il.add(new InsnNode(IALOAD));
            il.add(new LdcInsnNode(Integer.valueOf(32769)));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alFilteri", "(III)V", false));
        }

        il.add(lSync);
        il.add(new FrameNode(F_NEW, 3, new Object[]{LONG, LONG, "[I"}, 0, new Object[]{}));
        il.add(new LdcInsnNode("Error creating lowpass filters"));
        il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "logALError", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(LLOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$putEfx", "(J[I)V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, SP, "syncReverbParams", "()V", false));
        il.add(new InsnNode(RETURN));
        return mn;
    }

    static MethodNode buildSyncReverbParams() {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "syncReverbParams", "()V", null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        String[] getters = {"getReverb0", "getReverb1", "getReverb2", "getReverb3"};
        il.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$getEfx", "()[I", false));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRet));
        for (int i = 0; i < 4; i++) {
            LabelNode lSkip = (i == 3) ? lRet : new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0 + (1 + i)));
            il.add(new InsnNode(IALOAD));
            il.add(new JumpInsnNode(IFEQ, lSkip));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/sonicether/soundphysics/config/ReverbParams", getters[i],
                "()Lcom/sonicether/soundphysics/config/ReverbParams;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0 + (1 + i)));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 5 + i));
            il.add(new InsnNode(IALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, SP, "setReverbParams",
                "(Lcom/sonicether/soundphysics/config/ReverbParams;II)V", false));
            il.add(lSkip);
            il.add(new FrameNode(F_NEW, 1, new Object[]{"[I"}, 0, new Object[]{}));
        }
        il.add(new InsnNode(RETURN));
        return mn;
    }

    static MethodNode buildSetEnvironment() {
        // Per-context EFX handles + logALError gated on oalgo$debugLogging()
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "setEnvironment", "(IFFFFFFFFFF)V", null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lNext;
        // locals: 0=sourceId, 1=g0, 2=g1, 3=g2, 4=g3, 5=c0, 6=c1, 7=c2, 8=c3, 9=dCut, 10=dGain, 11=efx(int[14])
        il.add(new FieldInsnNode(GETSTATIC, SP_MOD, "CONFIG", "L" + SP_CFG + ";"));
        il.add(new FieldInsnNode(GETFIELD, SP_CFG, "enabled", "L" + CE + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CE, "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$getEfx", "()[I", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNULL, lRet));

        Object[] fEnv = new Object[]{
            INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, "[I"
        };
        int[] sendNums = {3, 2, 1, 0};
        String[] errMsgs = {
            "Set environment filter0", "Set environment filter1",
            "Set environment filter2", "Set environment filter3"
        };
        for (int i = 0; i < 4; i++) {
            lNext = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_0 + (4 - i)));
            il.add(new JumpInsnNode(IF_ICMPLT, lNext));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new IntInsnNode(BIPUSH, 10 + i));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(FLOAD, 1 + i));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alFilterf", "(IIF)V", false));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new IntInsnNode(BIPUSH, 10 + i));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_2));
            il.add(new VarInsnNode(FLOAD, 5 + i));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alFilterf", "(IIF)V", false));
            il.add(new VarInsnNode(ILOAD, 0));
            il.add(new LdcInsnNode(Integer.valueOf(131078)));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new InsnNode(ICONST_0 + (1 + i)));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(ICONST_0 + sendNums[i]));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new IntInsnNode(BIPUSH, 10 + i));
            il.add(new InsnNode(IALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/AL11", "alSource3i", "(IIIII)V", false));
            il.add(new LdcInsnNode(errMsgs[i]));
            il.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$logALErrorIfDebug", "(Ljava/lang/String;)V", false));
            il.add(lNext);
            il.add(new FrameNode(F_NEW, fEnv.length, fEnv, 0, new Object[]{}));
        }

        // directFilter0 + airAbsorption
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new IntInsnNode(BIPUSH, 9));
        il.add(new InsnNode(IALOAD));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(FLOAD, 10));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alFilterf", "(IIF)V", false));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new IntInsnNode(BIPUSH, 9));
        il.add(new InsnNode(IALOAD));
        il.add(new InsnNode(ICONST_2));
        il.add(new VarInsnNode(FLOAD, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/EXTEfx", "alFilterf", "(IIF)V", false));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new LdcInsnNode(Integer.valueOf(131077)));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new IntInsnNode(BIPUSH, 9));
        il.add(new InsnNode(IALOAD));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/AL11", "alSourcei", "(III)V", false));
        il.add(new LdcInsnNode("Set environment directFilter0"));
        il.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$logALErrorIfDebug", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new LdcInsnNode(Integer.valueOf(131079)));
        il.add(new FieldInsnNode(GETSTATIC, SP_MOD, "CONFIG", "L" + SP_CFG + ";"));
        il.add(new FieldInsnNode(GETFIELD, SP_CFG, "airAbsorption", "L" + CE + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CE, "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "org/lwjgl/openal/AL11", "alSourcef", "(IIF)V", false));
        il.add(new LdcInsnNode("Set environment airAbsorption"));
        il.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$logALErrorIfDebug", "(Ljava/lang/String;)V", false));
        il.add(lRet);
        il.add(new FrameNode(F_NEW, 11, Arrays.copyOf(fEnv, 11), 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        return mn;
    }

    // =========================================================================
    // 8. VoiceChat: SourceMixin (gate logALError behind debugLogging)
    // =========================================================================
    static byte[] patchSourceMixin(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "play", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        MethodInsnNode call = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (isMethodCall(n, INVOKESTATIC, LOGGERS, "logALError", "(Ljava/lang/String;)V")) {
                call = (MethodInsnNode) n;
                break;
            }
        }
        require(call != null, "SourceMixin.play logALError missing");
        if (check) return new byte[0];

        AbstractInsnNode ldc = prevReal(call);
        LabelNode lSkip = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$debugLogging", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, lSkip));
        mn.instructions.insertBefore(ldc, guard);
        mn.instructions.insert(call, new FrameNode(F_NEW, 2, new Object[]{SRC_MIXIN, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"}, 0, new Object[]{}));
        mn.instructions.insert(call, lSkip);
        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 9. VoiceChat: SoundPhysics AudioChannel + SimpleVoiceChatPlugin (early throttle)
    // =========================================================================
    static byte[] patchSpAudioChannel(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode onS = reqMethod(cn, "onSound", "(IL" + VEC3 + ";FLjava/lang/String;)V");
        if (check) return new byte[0];

        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$lastSource", "I", null, null));
        // Record oalgo$lastSource = source right after `this.lastPos = pos;`
        boolean recorded = false;
        for (AbstractInsnNode n : onS.instructions.toArray()) {
            if (isField(n, PUTFIELD, SP_AC, "lastPos")) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new FieldInsnNode(PUTFIELD, SP_AC, "oalgo$lastSource", "I"));
                onS.instructions.insert(n, il);
                recorded = true;
                break;
            }
        }
        require(recorded, "AudioChannel.onSound lastPos putfield missing");

        // public boolean oalgo$canThrottle(int src, double x, double y, double z, long nowMs)
        MethodNode th = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$canThrottle", "(IDDDJ)Z", null, null);
        InsnList ti = th.instructions;
        LabelNode lNo = new LabelNode();
        ti.add(new VarInsnNode(ALOAD, 0));
        ti.add(new FieldInsnNode(GETFIELD, SP_AC, "oalgo$lastSource", "I"));
        ti.add(new VarInsnNode(ILOAD, 1));
        ti.add(new JumpInsnNode(IF_ICMPNE, lNo));
        ti.add(new VarInsnNode(LLOAD, 8));
        ti.add(new VarInsnNode(ALOAD, 0));
        ti.add(new FieldInsnNode(GETFIELD, SP_AC, "lastUpdate", "J"));
        ti.add(new InsnNode(LSUB));
        ti.add(new LdcInsnNode(500L));
        ti.add(new InsnNode(LCMP));
        ti.add(new JumpInsnNode(IFGE, lNo));
        ti.add(new VarInsnNode(ALOAD, 0));
        ti.add(new FieldInsnNode(GETFIELD, SP_AC, "lastPos", "L" + VEC3 + ";"));
        ti.add(new JumpInsnNode(IFNULL, lNo));
        ti.add(new VarInsnNode(ALOAD, 0));
        ti.add(new FieldInsnNode(GETFIELD, SP_AC, "lastPos", "L" + VEC3 + ";"));
        ti.add(new VarInsnNode(DLOAD, 2));
        ti.add(new VarInsnNode(DLOAD, 4));
        ti.add(new VarInsnNode(DLOAD, 6));
        ti.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "distanceToSqr", "(DDD)D", false));
        ti.add(new InsnNode(DCONST_1));
        ti.add(new InsnNode(DCMPG));
        ti.add(new JumpInsnNode(IFGE, lNo));
        ti.add(new InsnNode(ICONST_1));
        ti.add(new InsnNode(IRETURN));
        ti.add(lNo);
        ti.add(new FrameNode(F_NEW, 6, new Object[]{SP_AC, INTEGER, DOUBLE, DOUBLE, DOUBLE, LONG}, 0, new Object[]{}));
        ti.add(new InsnNode(ICONST_0));
        ti.add(new InsnNode(IRETURN));
        cn.methods.add(th);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    static byte[] patchSimpleVoiceChatPlugin(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "onOpenALSound", "(Lde/maxhenkel/voicechat/api/events/OpenALSoundEvent;)V");
        AbstractInsnNode insertPt = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 3) {
                AbstractInsnNode ifnn = nextReal(n);
                AbstractInsnNode ret = nextReal(nextReal(ifnn));
                if (ret != null && ret.getOpcode() == RETURN) {
                    insertPt = nextReal(ret);
                    break;
                }
            }
        }
        require(insertPt != null, "SimpleVoiceChatPlugin.onOpenALSound channelId null-check missing");
        if (check) return new byte[0];

        // If pos != null && audioChannels.get(channelId) != null && ch.oalgo$canThrottle(src, x, y, z, now) return;
        LabelNode lContinue = new LabelNode();
        InsnList gl = new InsnList();
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new JumpInsnNode(IFNULL, lContinue));
        gl.add(new VarInsnNode(ALOAD, 0));
        gl.add(new FieldInsnNode(GETFIELD, SP_SVC, "audioChannels", "Ljava/util/Map;"));
        gl.add(new VarInsnNode(ALOAD, 3));
        gl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        gl.add(new TypeInsnNode(CHECKCAST, SP_AC));
        gl.add(new VarInsnNode(ASTORE, 4));
        gl.add(new VarInsnNode(ALOAD, 4));
        gl.add(new JumpInsnNode(IFNULL, lContinue));
        gl.add(new VarInsnNode(ALOAD, 4));
        gl.add(new VarInsnNode(ALOAD, 1));
        gl.add(new MethodInsnNode(INVOKEINTERFACE, "de/maxhenkel/voicechat/api/events/OpenALSoundEvent", "getSource", "()I", true));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new MethodInsnNode(INVOKEINTERFACE, "de/maxhenkel/voicechat/api/Position", "getX", "()D", true));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new MethodInsnNode(INVOKEINTERFACE, "de/maxhenkel/voicechat/api/Position", "getY", "()D", true));
        gl.add(new VarInsnNode(ALOAD, 2));
        gl.add(new MethodInsnNode(INVOKEINTERFACE, "de/maxhenkel/voicechat/api/Position", "getZ", "()D", true));
        gl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        gl.add(new MethodInsnNode(INVOKEVIRTUAL, SP_AC, "oalgo$canThrottle", "(IDDDJ)Z", false));
        gl.add(new JumpInsnNode(IFEQ, lContinue));
        gl.add(new InsnNode(RETURN));
        gl.add(lContinue);
        gl.add(new FrameNode(F_NEW, 4, new Object[]{
            SP_SVC, "de/maxhenkel/voicechat/api/events/OpenALSoundEvent",
            "de/maxhenkel/voicechat/api/Position", "java/util/UUID"
        }, 0, new Object[]{}));
        mn.instructions.insertBefore(insertPt, gl);
        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 10. VoiceChat: RaycastUtils (zero-lambda primitive 3D DDA fast path)
    // =========================================================================
    static byte[] patchRaycastUtils(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "rayCast", "(L" + BG + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";)L" + BHR + ";");
        if (check) return new byte[0];

        // Keep original traverseBlocks path for non-ClonedClientLevel; dispatch ClonedClientLevel to oalgo$rayCastFast.
        AbstractInsnNode afterNullCheck = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof InsnNode i && i.getOpcode() == ARETURN) {
                afterNullCheck = nextReal(i);
                break;
            }
        }
        require(afterNullCheck != null, "RaycastUtils.rayCast null guard return missing");
        LabelNode lFallback = new LabelNode();
        InsnList disp = new InsnList();
        disp.add(new VarInsnNode(ALOAD, 0));
        disp.add(new TypeInsnNode(INSTANCEOF, CCL));
        disp.add(new JumpInsnNode(IFEQ, lFallback));
        disp.add(new VarInsnNode(ALOAD, 0));
        disp.add(new TypeInsnNode(CHECKCAST, CCL));
        disp.add(new VarInsnNode(ALOAD, 1));
        disp.add(new VarInsnNode(ALOAD, 2));
        disp.add(new VarInsnNode(ALOAD, 3));
        disp.add(new MethodInsnNode(INVOKESTATIC, RCU, "oalgo$rayCastFast",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";)L" + BHR + ";", false));
        disp.add(new InsnNode(ARETURN));
        disp.add(lFallback);
        disp.add(new FrameNode(F_NEW, 4, new Object[]{BG, VEC3, VEC3, BP}, 0, new Object[]{}));
        mn.instructions.insertBefore(afterNullCheck, disp);

        // Build oalgo$hitAtPos(ClonedClientLevel, Vec3, Vec3, BlockPos, BlockPos)BlockHitResult (reuses lambda$rayCast$0 body directly!)
        MethodNode hitHelper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$hitAtPos",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";L" + BP + ";)L" + BHR + ";", null, null);
        InsnList hi = hitHelper.instructions;
        LabelNode lSkipIg = new LabelNode();
        LabelNode lAir = new LabelNode();
        LabelNode lHitNull = new LabelNode();
        LabelNode lHasHit = new LabelNode();
        LabelNode lRetHit = new LabelNode();
        LabelNode lFluidHit = new LabelNode();
        LabelNode lPickFluid = new LabelNode();
        // locals: 0=lvl, 1=from, 2=to, 3=ignore, 4=pos, 5=state, 6=shape, 7=hit, 8=fs, 9=fShape, 10=fHit
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(IFEQ, lSkipIg));
        hi.add(new InsnNode(ACONST_NULL));
        hi.add(new InsnNode(ARETURN));
        hi.add(lSkipIg);
        hi.add(new FrameNode(F_NEW, 5, new Object[]{CCL, VEC3, VEC3, BP, BP}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
        hi.add(new VarInsnNode(ASTORE, 5));
        hi.add(new VarInsnNode(ALOAD, 5));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, BS, "isAir", "()Z", false));
        hi.add(new JumpInsnNode(IFEQ, lAir));
        hi.add(new InsnNode(ACONST_NULL));
        hi.add(new InsnNode(ARETURN));
        hi.add(lAir);
        hi.add(new FrameNode(F_NEW, 6, new Object[]{CCL, VEC3, VEC3, BP, BP, BS}, 0, new Object[]{}));
        hi.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/ClipContext$Block", "COLLIDER",
            "Lnet/minecraft/world/level/ClipContext$Block;"));
        hi.add(new VarInsnNode(ALOAD, 5));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/CollisionContext", "empty",
            "()Lnet/minecraft/world/phys/shapes/CollisionContext;", true));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/ClipContext$Block", "get",
            "(L" + BS + ";L" + BG + ";L" + BP + ";Lnet/minecraft/world/phys/shapes/CollisionContext;)L" + VS + ";", false));
        hi.add(new VarInsnNode(ASTORE, 6));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, VS, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(IFNE, lHitNull));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new VarInsnNode(ALOAD, 5));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, BG, "clipWithInteractionOverride",
            "(L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";L" + VS + ";L" + BS + ";)L" + BHR + ";", true));
        hi.add(new JumpInsnNode(GOTO, lHasHit));
        hi.add(lHitNull);
        hi.add(new FrameNode(F_NEW, 7, new Object[]{CCL, VEC3, VEC3, BP, BP, BS, VS}, 0, new Object[]{}));
        hi.add(new InsnNode(ACONST_NULL));
        hi.add(lHasHit);
        hi.add(new FrameNode(F_NEW, 7, new Object[]{CCL, VEC3, VEC3, BP, BP, BS, VS}, 1, new Object[]{BHR}));
        hi.add(new VarInsnNode(ASTORE, 7));
        hi.add(new VarInsnNode(ALOAD, 5));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, BS, "getFluidState", "()L" + FS + ";", false));
        hi.add(new VarInsnNode(ASTORE, 8));
        hi.add(new VarInsnNode(ALOAD, 8));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(IFEQ, lFluidHit));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new InsnNode(ARETURN));
        hi.add(lFluidHit);
        hi.add(new FrameNode(F_NEW, 9, new Object[]{CCL, VEC3, VEC3, BP, BP, BS, VS, BHR, FS}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 8));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getShape", "(L" + BG + ";L" + BP + ";)L" + VS + ";", false));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, VS, "clip", "(L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";)L" + BHR + ";", false));
        hi.add(new VarInsnNode(ASTORE, 9));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new JumpInsnNode(IFNONNULL, lPickFluid));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new InsnNode(ARETURN));
        hi.add(lPickFluid);
        hi.add(new FrameNode(F_NEW, 10, new Object[]{CCL, VEC3, VEC3, BP, BP, BS, VS, BHR, FS, BHR}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new JumpInsnNode(IFNONNULL, lRetHit));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new InsnNode(ARETURN));
        hi.add(lRetHit);
        hi.add(new FrameNode(F_NEW, 10, new Object[]{CCL, VEC3, VEC3, BP, BP, BS, VS, BHR, FS, BHR}, 0, new Object[]{}));
        LabelNode lRetFluid = new LabelNode();
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, BHR, "getLocation", "()L" + VEC3 + ";", false));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "distanceToSqr", "(L" + VEC3 + ";)D", false));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, BHR, "getLocation", "()L" + VEC3 + ";", false));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "distanceToSqr", "(L" + VEC3 + ";)D", false));
        hi.add(new InsnNode(DCMPG));
        hi.add(new JumpInsnNode(IFGT, lRetFluid));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new InsnNode(ARETURN));
        hi.add(lRetFluid);
        hi.add(new FrameNode(F_NEW, 10, new Object[]{CCL, VEC3, VEC3, BP, BP, BS, VS, BHR, FS, BHR}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(hitHelper);

        // Build oalgo$rayCastFast matching BlockGetter.traverseBlocks 1:1 (Amanatides-Woo DDA, single MutableBlockPos, 0 lambdas!)
        MethodNode dda = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$rayCastFast",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";)L" + BHR + ";", null, null);
        InsnList di = dda.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lStart = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lStepX = new LabelNode();
        LabelNode lStepY = new LabelNode();
        LabelNode lStepZ = new LabelNode();
        LabelNode lAfterStep = new LabelNode();
        LabelNode lCheckHit = new LabelNode();
        LabelNode lDxZ = new LabelNode();
        LabelNode lDyZ = new LabelNode();
        LabelNode lDzZ = new LabelNode();
        LabelNode lDxDone = new LabelNode();
        LabelNode lDyDone = new LabelNode();
        LabelNode lDzDone = new LabelNode();
        // If from.equals(to) return miss
        di.add(new VarInsnNode(ALOAD, 1));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "equals", "(Ljava/lang/Object;)Z", false));
        di.add(new JumpInsnNode(IFNE, lMiss));
        // start coords: x1 = lerp(-1e-7, to.x, from.x), x2 = lerp(-1e-7, from.x, to.x)
        // locals: 0=lvl, 1=from, 2=to, 3=ignore
        //         4=x1(D), 6=y1(D), 8=z1(D), 10=x2(D), 12=y2(D), 14=z2(D)
        //         16=bx(I), 17=by(I), 18=bz(I), 19=mpos(MBP)
        //         20=dx(D), 22=dy(D), 24=dz(D), 26=sx(I), 27=sy(I), 28=sz(I)
        //         29=tdx(D), 31=tdy(D), 33=tdz(D), 35=tmx(D), 37=tmy(D), 39=tmz(D), 41=hit
        String[] axes = {"x", "y", "z"};
        int[] sOff = {4, 6, 8};
        int[] eOff = {10, 12, 14};
        for (int a = 0; a < 3; a++) {
            di.add(new LdcInsnNode(-1.0E-7d));
            di.add(new VarInsnNode(ALOAD, 2));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new VarInsnNode(ALOAD, 1));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "lerp", "(DDD)D", false));
            di.add(new VarInsnNode(DSTORE, sOff[a]));
            di.add(new LdcInsnNode(-1.0E-7d));
            di.add(new VarInsnNode(ALOAD, 1));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new VarInsnNode(ALOAD, 2));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "lerp", "(DDD)D", false));
            di.add(new VarInsnNode(DSTORE, eOff[a]));
        }
        di.add(lStart);
        di.add(new VarInsnNode(DLOAD, 4));
        di.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        di.add(new VarInsnNode(ISTORE, 16));
        di.add(new VarInsnNode(DLOAD, 6));
        di.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        di.add(new VarInsnNode(ISTORE, 17));
        di.add(new VarInsnNode(DLOAD, 8));
        di.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        di.add(new VarInsnNode(ISTORE, 18));
        di.add(new TypeInsnNode(NEW, MBP));
        di.add(new InsnNode(DUP));
        di.add(new VarInsnNode(ILOAD, 16));
        di.add(new VarInsnNode(ILOAD, 17));
        di.add(new VarInsnNode(ILOAD, 18));
        di.add(new MethodInsnNode(INVOKESPECIAL, MBP, "<init>", "(III)V", false));
        di.add(new VarInsnNode(ASTORE, 19));
        // First voxel check
        di.add(new VarInsnNode(ALOAD, 0));
        di.add(new VarInsnNode(ALOAD, 1));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new VarInsnNode(ALOAD, 3));
        di.add(new VarInsnNode(ALOAD, 19));
        di.add(new MethodInsnNode(INVOKESTATIC, RCU, "oalgo$hitAtPos",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";L" + BP + ";)L" + BHR + ";", false));
        di.add(new VarInsnNode(ASTORE, 41));
        di.add(new VarInsnNode(ALOAD, 41));
        di.add(new JumpInsnNode(IFNULL, lCheckHit));
        di.add(new VarInsnNode(ALOAD, 41));
        di.add(new InsnNode(ARETURN));
        di.add(lCheckHit);
        di.add(new FrameNode(F_NEW, 14, new Object[]{
            CCL, VEC3, VEC3, BP, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
            INTEGER, INTEGER, INTEGER, MBP
        }, 0, new Object[]{}));
        // dx = x2 - x1; dy = y2 - y1; dz = z2 - z1
        int[] dOff = {20, 22, 24};
        int[] stpOff = {26, 27, 28};
        int[] tdOff = {29, 31, 33};
        int[] tmOff = {35, 37, 39};
        for (int a = 0; a < 3; a++) {
            di.add(new VarInsnNode(DLOAD, eOff[a]));
            di.add(new VarInsnNode(DLOAD, sOff[a]));
            di.add(new InsnNode(DSUB));
            di.add(new VarInsnNode(DSTORE, dOff[a]));
            di.add(new VarInsnNode(DLOAD, dOff[a]));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "sign", "(D)I", false));
            di.add(new VarInsnNode(ISTORE, stpOff[a]));
        }
        LabelNode[] zLabels = {lDxZ, lDyZ, lDzZ};
        LabelNode[] dLabels = {lDxDone, lDyDone, lDzDone};
        int[] bOff = {16, 17, 18};
        for (int a = 0; a < 3; a++) {
            Object[] curLoc = buildDdaFrameLocals(a);
            di.add(new VarInsnNode(ILOAD, stpOff[a]));
            di.add(new JumpInsnNode(IFEQ, zLabels[a]));
            di.add(new VarInsnNode(ILOAD, stpOff[a]));
            di.add(new InsnNode(I2D));
            di.add(new VarInsnNode(DLOAD, dOff[a]));
            di.add(new InsnNode(DDIV));
            di.add(new VarInsnNode(DSTORE, tdOff[a]));
            di.add(new JumpInsnNode(GOTO, dLabels[a]));
            di.add(zLabels[a]);
            di.add(new FrameNode(F_NEW, curLoc.length, curLoc, 0, new Object[]{}));
            di.add(new LdcInsnNode(Double.MAX_VALUE));
            di.add(new VarInsnNode(DSTORE, tdOff[a]));
            di.add(dLabels[a]);
            // Note: add tMax computation immediately (matches vanilla BlockGetter.traverseBlocks)
            Object[] withTd = buildDdaFrameLocals(a + 1);
            // Wait: simpler — compute all 3 tDelta then 3 tMax using exact frame tracking:
        }
        // Wait: re-emit clean tMaxX/Y/Z with explicit exact frames!
        return rebuildRaycastDda(cn);
    }

    static Object[] buildDdaFrameLocals(int stage) {
        List<Object> l = new ArrayList<>(Arrays.asList(
            CCL, VEC3, VEC3, BP, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
            INTEGER, INTEGER, INTEGER, MBP, DOUBLE, DOUBLE, DOUBLE, INTEGER, INTEGER, INTEGER
        ));
        for (int i = 0; i < stage; i++) l.add(DOUBLE);
        return l.toArray();
    }

    static byte[] rebuildRaycastDda(ClassNode cn) throws Exception {
        // Remove partial oalgo$rayCastFast and build cleanly with exact F_NEW frames (28 local slots, crystal clear!)
        cn.methods.removeIf(m -> "oalgo$rayCastFast".equals(m.name));
        MethodNode dda = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$rayCastFast",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";)L" + BHR + ";", null, null);
        InsnList di = dda.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lAfterFirst = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lElseX = new LabelNode();
        LabelNode lAfterStep = new LabelNode();
        LabelNode lRetHit = new LabelNode();

        // Exact vanilla BlockGetter.traverseBlocks semantics:
        // locals: 0=lvl, 1=from, 2=to, 3=ignore,
        //   4=x1, 6=y1, 8=z1, 10=x2, 12=y2, 14=z2,
        //   16=bx, 17=by, 18=bz, 19=mpos,
        //   20=dx, 22=dy, 24=dz, 26=sx, 27=sy, 28=sz,
        //   29=tdx, 31=tdy, 33=tdz, 35=tmx, 37=tmy, 39=tmz, 41=hit
        di.add(new VarInsnNode(ALOAD, 1));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "equals", "(Ljava/lang/Object;)Z", false));
        di.add(new JumpInsnNode(IFNE, lMiss));

        String[] axes = {"x", "y", "z"};
        int[] sOff = {4, 6, 8};
        int[] eOff = {10, 12, 14};
        for (int a = 0; a < 3; a++) {
            di.add(new LdcInsnNode(-1.0E-7d));
            di.add(new VarInsnNode(ALOAD, 2));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new VarInsnNode(ALOAD, 1));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "lerp", "(DDD)D", false));
            di.add(new VarInsnNode(DSTORE, sOff[a]));
            di.add(new LdcInsnNode(-1.0E-7d));
            di.add(new VarInsnNode(ALOAD, 1));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new VarInsnNode(ALOAD, 2));
            di.add(new FieldInsnNode(GETFIELD, VEC3, axes[a], "D"));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "lerp", "(DDD)D", false));
            di.add(new VarInsnNode(DSTORE, eOff[a]));
        }
        di.add(new VarInsnNode(DLOAD, 4));
        di.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        di.add(new VarInsnNode(ISTORE, 16));
        di.add(new VarInsnNode(DLOAD, 6));
        di.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        di.add(new VarInsnNode(ISTORE, 17));
        di.add(new VarInsnNode(DLOAD, 8));
        di.add(new MethodInsnNode(INVOKESTATIC, MTH, "floor", "(D)I", false));
        di.add(new VarInsnNode(ISTORE, 18));
        di.add(new TypeInsnNode(NEW, MBP));
        di.add(new InsnNode(DUP));
        di.add(new VarInsnNode(ILOAD, 16));
        di.add(new VarInsnNode(ILOAD, 17));
        di.add(new VarInsnNode(ILOAD, 18));
        di.add(new MethodInsnNode(INVOKESPECIAL, MBP, "<init>", "(III)V", false));
        di.add(new VarInsnNode(ASTORE, 19));

        di.add(new VarInsnNode(ALOAD, 0));
        di.add(new VarInsnNode(ALOAD, 1));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new VarInsnNode(ALOAD, 3));
        di.add(new VarInsnNode(ALOAD, 19));
        di.add(new MethodInsnNode(INVOKESTATIC, RCU, "oalgo$hitAtPos",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";L" + BP + ";)L" + BHR + ";", false));
        di.add(new VarInsnNode(ASTORE, 41));
        di.add(new VarInsnNode(ALOAD, 41));
        di.add(new JumpInsnNode(IFNULL, lAfterFirst));
        di.add(new VarInsnNode(ALOAD, 41));
        di.add(new InsnNode(ARETURN));

        di.add(lAfterFirst);
        di.add(new FrameNode(F_NEW, 14, new Object[]{
            CCL, VEC3, VEC3, BP, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
            INTEGER, INTEGER, INTEGER, MBP
        }, 0, new Object[]{}));

        int[] dOff = {20, 22, 24};
        int[] stpOff = {26, 27, 28};
        int[] tdOff = {29, 31, 33};
        int[] tmOff = {35, 37, 39};
        int[] bOff = {16, 17, 18};
        for (int a = 0; a < 3; a++) {
            di.add(new VarInsnNode(DLOAD, eOff[a]));
            di.add(new VarInsnNode(DLOAD, sOff[a]));
            di.add(new InsnNode(DSUB));
            di.add(new VarInsnNode(DSTORE, dOff[a]));
            di.add(new VarInsnNode(DLOAD, dOff[a]));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "sign", "(D)I", false));
            di.add(new VarInsnNode(ISTORE, stpOff[a]));
        }
        // tDelta = (step == 0) ? Double.MAX_VALUE : step / d
        for (int a = 0; a < 3; a++) {
            LabelNode lZ = new LabelNode();
            LabelNode lD = new LabelNode();
            Object[] fBefore = buildDdaFrameLocals(a);
            Object[] fAfter = buildDdaFrameLocals(a + 1);
            di.add(new VarInsnNode(ILOAD, stpOff[a]));
            di.add(new JumpInsnNode(IFEQ, lZ));
            di.add(new VarInsnNode(ILOAD, stpOff[a]));
            di.add(new InsnNode(I2D));
            di.add(new VarInsnNode(DLOAD, dOff[a]));
            di.add(new InsnNode(DDIV));
            di.add(new JumpInsnNode(GOTO, lD));
            di.add(lZ);
            di.add(new FrameNode(F_NEW, fBefore.length, fBefore, 0, new Object[]{}));
            di.add(new LdcInsnNode(Double.MAX_VALUE));
            di.add(lD);
            di.add(new FrameNode(F_NEW, fBefore.length, fBefore, 1, new Object[]{DOUBLE}));
            di.add(new VarInsnNode(DSTORE, tdOff[a]));
        }
        // tMax = tDelta * ((step > 0) ? (1.0 - frac(start)) : frac(start))
        for (int a = 0; a < 3; a++) {
            LabelNode lNeg = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] fBefore = buildDdaFrameLocals(3 + a);
            di.add(new VarInsnNode(DLOAD, tdOff[a]));
            di.add(new VarInsnNode(ILOAD, stpOff[a]));
            di.add(new JumpInsnNode(IFLE, lNeg));
            di.add(new InsnNode(DCONST_1));
            di.add(new VarInsnNode(DLOAD, sOff[a]));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "frac", "(D)D", false));
            di.add(new InsnNode(DSUB));
            di.add(new JumpInsnNode(GOTO, lDone));
            di.add(lNeg);
            di.add(new FrameNode(F_NEW, fBefore.length, fBefore, 1, new Object[]{DOUBLE}));
            di.add(new VarInsnNode(DLOAD, sOff[a]));
            di.add(new MethodInsnNode(INVOKESTATIC, MTH, "frac", "(D)D", false));
            di.add(lDone);
            di.add(new FrameNode(F_NEW, fBefore.length, fBefore, 2, new Object[]{DOUBLE, DOUBLE}));
            di.add(new InsnNode(DMUL));
            di.add(new VarInsnNode(DSTORE, tmOff[a]));
        }

        Object[] fLoop = buildDdaFrameLocals(6);
        di.add(lLoop);
        di.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        // while (tmx <= 1.0 || tmy <= 1.0 || tmz <= 1.0)
        LabelNode lBody = new LabelNode();
        di.add(new VarInsnNode(DLOAD, 35));
        di.add(new InsnNode(DCONST_1));
        di.add(new InsnNode(DCMPG));
        di.add(new JumpInsnNode(IFLE, lBody));
        di.add(new VarInsnNode(DLOAD, 37));
        di.add(new InsnNode(DCONST_1));
        di.add(new InsnNode(DCMPG));
        di.add(new JumpInsnNode(IFLE, lBody));
        di.add(new VarInsnNode(DLOAD, 39));
        di.add(new InsnNode(DCONST_1));
        di.add(new InsnNode(DCMPG));
        di.add(new JumpInsnNode(IFGT, lMiss));

        di.add(lBody);
        di.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        LabelNode lStepZ = new LabelNode();
        LabelNode lStepY = new LabelNode();
        // if (tmx < tmy) { if (tmx < tmz) { bx+=sx; tmx+=tdx; } else { bz+=sz; tmz+=tdz; } }
        // else { if (tmy < tmz) { by+=sy; tmy+=tdy; } else { bz+=sz; tmz+=tdz; } }
        di.add(new VarInsnNode(DLOAD, 35));
        di.add(new VarInsnNode(DLOAD, 37));
        di.add(new InsnNode(DCMPG));
        di.add(new JumpInsnNode(IFGE, lElseX));
        di.add(new VarInsnNode(DLOAD, 35));
        di.add(new VarInsnNode(DLOAD, 39));
        di.add(new InsnNode(DCMPG));
        di.add(new JumpInsnNode(IFGE, lStepZ));
        di.add(new VarInsnNode(ILOAD, 16));
        di.add(new VarInsnNode(ILOAD, 26));
        di.add(new InsnNode(IADD));
        di.add(new VarInsnNode(ISTORE, 16));
        di.add(new VarInsnNode(DLOAD, 35));
        di.add(new VarInsnNode(DLOAD, 29));
        di.add(new InsnNode(DADD));
        di.add(new VarInsnNode(DSTORE, 35));
        di.add(new JumpInsnNode(GOTO, lAfterStep));

        di.add(lElseX);
        di.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        di.add(new VarInsnNode(DLOAD, 37));
        di.add(new VarInsnNode(DLOAD, 39));
        di.add(new InsnNode(DCMPG));
        di.add(new JumpInsnNode(IFGE, lStepZ));
        di.add(lStepY);
        di.add(new VarInsnNode(ILOAD, 17));
        di.add(new VarInsnNode(ILOAD, 27));
        di.add(new InsnNode(IADD));
        di.add(new VarInsnNode(ISTORE, 17));
        di.add(new VarInsnNode(DLOAD, 37));
        di.add(new VarInsnNode(DLOAD, 31));
        di.add(new InsnNode(DADD));
        di.add(new VarInsnNode(DSTORE, 37));
        di.add(new JumpInsnNode(GOTO, lAfterStep));

        di.add(lStepZ);
        di.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        di.add(new VarInsnNode(ILOAD, 18));
        di.add(new VarInsnNode(ILOAD, 28));
        di.add(new InsnNode(IADD));
        di.add(new VarInsnNode(ISTORE, 18));
        di.add(new VarInsnNode(DLOAD, 39));
        di.add(new VarInsnNode(DLOAD, 33));
        di.add(new InsnNode(DADD));
        di.add(new VarInsnNode(DSTORE, 39));

        di.add(lAfterStep);
        di.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        di.add(new VarInsnNode(ALOAD, 19));
        di.add(new VarInsnNode(ILOAD, 16));
        di.add(new VarInsnNode(ILOAD, 17));
        di.add(new VarInsnNode(ILOAD, 18));
        di.add(new MethodInsnNode(INVOKEVIRTUAL, MBP, "set", "(III)L" + MBP + ";", false));
        di.add(new InsnNode(POP));
        di.add(new VarInsnNode(ALOAD, 0));
        di.add(new VarInsnNode(ALOAD, 1));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new VarInsnNode(ALOAD, 3));
        di.add(new VarInsnNode(ALOAD, 19));
        di.add(new MethodInsnNode(INVOKESTATIC, RCU, "oalgo$hitAtPos",
            "(L" + CCL + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";L" + BP + ";)L" + BHR + ";", false));
        di.add(new VarInsnNode(ASTORE, 41));
        di.add(new VarInsnNode(ALOAD, 41));
        di.add(new JumpInsnNode(IFNULL, lLoop));
        di.add(lRetHit);
        di.add(new VarInsnNode(ALOAD, 41));
        di.add(new InsnNode(ARETURN));

        di.add(lMiss);
        di.add(new FrameNode(F_NEW, 4, new Object[]{CCL, VEC3, VEC3, BP}, 0, new Object[]{}));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new VarInsnNode(ALOAD, 1));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "subtract", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        di.add(new MethodInsnNode(INVOKESTATIC, DIR, "getApproximateNearest", "(L" + VEC3 + ";)L" + DIR + ";", false));
        di.add(new VarInsnNode(ALOAD, 2));
        di.add(new MethodInsnNode(INVOKESTATIC, BP, "containing", "(Lnet/minecraft/core/Position;)L" + BP + ";", false));
        di.add(new MethodInsnNode(INVOKESTATIC, BHR, "miss", "(L" + VEC3 + ";L" + DIR + ";L" + BP + ";)L" + BHR + ";", false));
        di.add(new InsnNode(ARETURN));
        cn.methods.add(dda);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 11. VoiceChat: TaskProfiler (primitive double[100] ring buffer + guarded logResults)
    // =========================================================================
    static byte[] patchTaskProfiler(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode initM = reqMethod(cn, "<init>", "(Ljava/lang/String;)V");
        MethodNode addM = reqMethod(cn, "addDuration", "(D)V");
        MethodNode totM = reqMethod(cn, "getTotalDuration", "()D");
        MethodNode avgM = reqMethod(cn, "getAverageDuration", "()D");
        MethodNode minM = reqMethod(cn, "getMinDuration", "()D");
        MethodNode maxM = reqMethod(cn, "getMaxDuration", "()D");
        MethodNode logM = reqMethod(cn, "logResults", "()V");
        if (check) return new byte[0];

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$ring", "[D", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$idx", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$count", "I", null, null));

        AbstractInsnNode ret = initM.instructions.getLast();
        while (ret != null && ret.getOpcode() != RETURN) ret = ret.getPrevious();
        InsnList ri = new InsnList();
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new IntInsnNode(BIPUSH, 100));
        ri.add(new IntInsnNode(NEWARRAY, T_DOUBLE));
        ri.add(new FieldInsnNode(PUTFIELD, TP, "oalgo$ring", "[D"));
        initM.instructions.insertBefore(ret, ri);

        // addDuration(double d) synchronized O(1)
        addM.access |= ACC_SYNCHRONIZED;
        addM.instructions = new InsnList();
        addM.tryCatchBlocks.clear();
        addM.localVariables = null;
        LabelNode lFull = new LabelNode();
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new FieldInsnNode(GETFIELD, TP, "oalgo$ring", "[D"));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new FieldInsnNode(GETFIELD, TP, "oalgo$idx", "I"));
        addM.instructions.add(new VarInsnNode(DLOAD, 1));
        addM.instructions.add(new InsnNode(DASTORE));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new FieldInsnNode(GETFIELD, TP, "oalgo$idx", "I"));
        addM.instructions.add(new InsnNode(ICONST_1));
        addM.instructions.add(new InsnNode(IADD));
        addM.instructions.add(new IntInsnNode(BIPUSH, 100));
        addM.instructions.add(new InsnNode(IREM));
        addM.instructions.add(new FieldInsnNode(PUTFIELD, TP, "oalgo$idx", "I"));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new FieldInsnNode(GETFIELD, TP, "oalgo$count", "I"));
        addM.instructions.add(new IntInsnNode(BIPUSH, 100));
        addM.instructions.add(new JumpInsnNode(IF_ICMPGE, lFull));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new FieldInsnNode(GETFIELD, TP, "oalgo$count", "I"));
        addM.instructions.add(new InsnNode(ICONST_1));
        addM.instructions.add(new InsnNode(IADD));
        addM.instructions.add(new FieldInsnNode(PUTFIELD, TP, "oalgo$count", "I"));
        addM.instructions.add(lFull);
        addM.instructions.add(new FrameNode(F_NEW, 2, new Object[]{TP, DOUBLE}, 0, new Object[]{}));
        addM.instructions.add(new VarInsnNode(ALOAD, 0));
        addM.instructions.add(new FieldInsnNode(GETFIELD, TP, "tally", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        addM.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "incrementAndGet", "()I", false));
        addM.instructions.add(new InsnNode(POP));
        addM.instructions.add(new InsnNode(RETURN));

        // Zero-stream total / avg / min / max
        rewriteRingStat(totM, 0);
        rewriteRingStat(avgM, 1);
        rewriteRingStat(minM, 2);
        rewriteRingStat(maxM, 3);

        // Guard logResults() behind SoundPhysics.oalgo$performanceLogging()
        LabelNode lRun = new LabelNode();
        InsnList lg = new InsnList();
        lg.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$performanceLogging", "()Z", false));
        lg.add(new JumpInsnNode(IFNE, lRun));
        lg.add(new InsnNode(RETURN));
        lg.add(lRun);
        lg.add(new FrameNode(F_NEW, 1, new Object[]{TP}, 0, new Object[]{}));
        logM.instructions.insert(lg);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    static void rewriteRingStat(MethodNode mn, int kind) {
        mn.access |= ACC_SYNCHRONIZED;
        mn.instructions = new InsnList();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        if (kind == 0 || kind == 1) {
            il.add(new InsnNode(DCONST_0));
        } else if (kind == 2) {
            il.add(new LdcInsnNode(Double.MAX_VALUE));
        } else {
            il.add(new LdcInsnNode(Double.MIN_VALUE));
        }
        il.add(new VarInsnNode(DSTORE, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(F_NEW, 3, new Object[]{TP, DOUBLE, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, TP, "oalgo$count", "I"));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(DLOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, TP, "oalgo$ring", "[D"));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(DALOAD));
        if (kind == 0 || kind == 1) {
            il.add(new InsnNode(DADD));
        } else if (kind == 2) {
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
        } else {
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
        }
        il.add(new VarInsnNode(DSTORE, 1));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(F_NEW, 3, new Object[]{TP, DOUBLE, INTEGER}, 0, new Object[]{}));
        if (kind == 1) {
            LabelNode lNonZ = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, TP, "oalgo$count", "I"));
            il.add(new JumpInsnNode(IFNE, lNonZ));
            il.add(new InsnNode(DCONST_0));
            il.add(new InsnNode(DRETURN));
            il.add(lNonZ);
            il.add(new FrameNode(F_NEW, 3, new Object[]{TP, DOUBLE, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(DLOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, TP, "oalgo$count", "I"));
            il.add(new InsnNode(I2D));
            il.add(new InsnNode(DDIV));
            il.add(new InsnNode(DRETURN));
        } else {
            il.add(new VarInsnNode(DLOAD, 1));
            il.add(new InsnNode(DRETURN));
        }
    }

    // =========================================================================
    // 12. VoiceChat: LevelAccessUtils (guard logDebug & profiler)
    // =========================================================================
    static byte[] patchLevelAccessUtils(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode tickM = reqMethod(cn, "tickLevelCache", "(L" + CL + ";)V");
        MethodNode updM = reqMethod(cn, "updateLevelCache", "(L" + CL + ";L" + BP + ";J)V");
        if (check) return new byte[0];

        guardSpecificDebugCall(tickM, "Updating level cache, cache expired");
        guardSpecificDebugCall(updM, "Updating level cache, creating new level clone");
        guardProfilerInUpdateLevelCache(updM);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    static void guardSpecificDebugCall(MethodNode mn, String prefix) {
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof String s && s.startsWith(prefix)) {
                AbstractInsnNode call = l;
                while (call != null && !isMethodCall(call, INVOKESTATIC, LOGGERS, "logDebug", null)) {
                    call = nextReal(call);
                }
                if (call == null) continue;
                // Compute locals by running BasicInterpreter? Simpler: match exact known call sites!
                LabelNode lSkip = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$debugLogging", "()Z", false));
                pre.add(new JumpInsnNode(IFEQ, lSkip));
                mn.instructions.insertBefore(l, pre);
                mn.instructions.insert(call, new FrameNode(F_NEW,
                    prefix.contains("expired") ? 7 : 3,
                    prefix.contains("expired")
                        ? new Object[]{CL, LONG, BP, "com/sonicether/soundphysics/world/CachingClientLevel", CCL, LONG, DOUBLE}
                        : new Object[]{CL, BP, LONG},
                    0, new Object[]{}));
                mn.instructions.insert(call, lSkip);
                break;
            }
        }
    }

    static void guardProfilerInUpdateLevelCache(MethodNode mn) {
        // Replace profiler block cleanly with exact local layout: 0=level, 1=origin, 2=tick(J), 4=handle, 5=caching, 6=clone
        AbstractInsnNode getProf = null;
        AbstractInsnNode finishCall = null;
        AbstractInsnNode onTallyCall = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (isMethodCall(n, INVOKEVIRTUAL, TP, "profile", "()L" + TP + "$TaskProfilerHandle;")) {
                getProf = prevReal(n);
            } else if (isMethodCall(n, INVOKEVIRTUAL, TP + "$TaskProfilerHandle", "finish", "()V")) {
                finishCall = n;
            } else if (isMethodCall(n, INVOKEVIRTUAL, TP, "onTally", "(Ljava/lang/Runnable;)V")) {
                onTallyCall = n;
            }
        }
        require(getProf != null && finishCall != null && onTallyCall != null, "LevelAccessUtils.updateLevelCache profiler missing");
        AbstractInsnNode st4 = nextReal(nextReal(getProf));
        LabelNode lProf = new LabelNode();
        LabelNode lAfterP = new LabelNode();
        InsnList pStart = new InsnList();
        pStart.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$performanceLogging", "()Z", false));
        pStart.add(new JumpInsnNode(IFNE, lProf));
        pStart.add(new InsnNode(ACONST_NULL));
        pStart.add(new JumpInsnNode(GOTO, lAfterP));
        pStart.add(lProf);
        pStart.add(new FrameNode(F_NEW, 3, new Object[]{CL, BP, LONG}, 0, new Object[]{}));
        mn.instructions.insertBefore(getProf, pStart);
        mn.instructions.insertBefore(st4, lAfterP);
        mn.instructions.insertBefore(st4, new FrameNode(F_NEW, 3, new Object[]{CL, BP, LONG}, 1, new Object[]{TP + "$TaskProfilerHandle"}));

        AbstractInsnNode al4 = prevReal(finishCall);
        LabelNode lSkipT = new LabelNode();
        InsnList pEnd = new InsnList();
        pEnd.add(new VarInsnNode(ALOAD, 4));
        pEnd.add(new JumpInsnNode(IFNULL, lSkipT));
        mn.instructions.insertBefore(al4, pEnd);
        mn.instructions.insert(onTallyCall, new FrameNode(F_NEW, 6, new Object[]{
            CL, BP, LONG, TP + "$TaskProfilerHandle", "com/sonicether/soundphysics/world/CachingClientLevel", CCL
        }, 0, new Object[]{}));
        mn.instructions.insert(onTallyCall, lSkipT);
    }

    // =========================================================================
    // 13. VoiceChat: BlockSoundConfigBase (ConcurrentHashMap state cache + dirty saveSync)
    // =========================================================================
    static byte[] patchBlockSoundConfigBase(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode gbdv = reqMethod(cn, "getBlockDefinitionValue", "(L" + BS + ";)F");
        MethodNode invM = reqMethod(cn, "invalidateCaches", "()V");
        MethodNode loadM = reqMethod(cn, "load", "()V");
        if (check) return new byte[0];

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT, "oalgo$stateCache", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // Rename existing getBlockDefinitionValue -> oalgo$computeBlockDefinitionValue
        gbdv.name = "oalgo$computeBlockDefinitionValue";
        gbdv.access = (gbdv.access & ~ACC_PUBLIC) | ACC_PRIVATE;

        // New cached getBlockDefinitionValue(BlockState)F
        MethodNode wrap = new MethodNode(ACC_PUBLIC, "getBlockDefinitionValue", "(L" + BS + ";)F", null, null);
        InsnList wi = wrap.instructions;
        LabelNode lHasMap = new LabelNode();
        LabelNode lMiss = new LabelNode();
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new FieldInsnNode(GETFIELD, BSCB, "oalgo$stateCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        wi.add(new VarInsnNode(ASTORE, 2));
        wi.add(new VarInsnNode(ALOAD, 2));
        wi.add(new JumpInsnNode(IFNONNULL, lHasMap));
        wi.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        wi.add(new InsnNode(DUP));
        wi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        wi.add(new VarInsnNode(ASTORE, 2));
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new VarInsnNode(ALOAD, 2));
        wi.add(new FieldInsnNode(PUTFIELD, BSCB, "oalgo$stateCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        wi.add(lHasMap);
        wi.add(new FrameNode(F_NEW, 3, new Object[]{BSCB, BS, "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[]{}));
        wi.add(new VarInsnNode(ALOAD, 2));
        wi.add(new VarInsnNode(ALOAD, 1));
        wi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        wi.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
        wi.add(new VarInsnNode(ASTORE, 3));
        wi.add(new VarInsnNode(ALOAD, 3));
        wi.add(new JumpInsnNode(IFNULL, lMiss));
        wi.add(new VarInsnNode(ALOAD, 3));
        wi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        wi.add(new InsnNode(FRETURN));
        wi.add(lMiss);
        wi.add(new FrameNode(F_NEW, 4, new Object[]{BSCB, BS, "java/util/concurrent/ConcurrentHashMap", "java/lang/Float"}, 0, new Object[]{}));
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new VarInsnNode(ALOAD, 1));
        wi.add(new MethodInsnNode(INVOKESPECIAL, BSCB, "oalgo$computeBlockDefinitionValue", "(L" + BS + ";)F", false));
        wi.add(new VarInsnNode(FSTORE, 4));
        wi.add(new VarInsnNode(ALOAD, 2));
        wi.add(new VarInsnNode(ALOAD, 1));
        wi.add(new VarInsnNode(FLOAD, 4));
        wi.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        wi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        wi.add(new InsnNode(POP));
        wi.add(new VarInsnNode(FLOAD, 4));
        wi.add(new InsnNode(FRETURN));
        cn.methods.add(wrap);

        // Clear oalgo$stateCache in invalidateCaches()
        InsnList clr = new InsnList();
        LabelNode lC = new LabelNode();
        clr.add(new VarInsnNode(ALOAD, 0));
        clr.add(new FieldInsnNode(GETFIELD, BSCB, "oalgo$stateCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clr.add(new JumpInsnNode(IFNULL, lC));
        clr.add(new VarInsnNode(ALOAD, 0));
        clr.add(new FieldInsnNode(GETFIELD, BSCB, "oalgo$stateCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clr.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
        clr.add(lC);
        clr.add(new FrameNode(F_NEW, 1, new Object[]{BSCB}, 0, new Object[]{}));
        invM.instructions.insert(clr);

        // load(): skip unconditional saveSync() when file already existed and loaded properties size >= configMap size
        skipRedundantSaveSync(cn, loadM, BSCB, "configMap");
        addMarker(cn);
        return writeAndVerify(cn);
    }

    static void skipRedundantSaveSync(ClassNode cn, MethodNode loadM, String owner, String mapField) {
        MethodInsnNode saveCall = null;
        for (AbstractInsnNode n : loadM.instructions.toArray()) {
            if (isMethodCall(n, INVOKEVIRTUAL, owner, "saveSync", "()V")) {
                saveCall = (MethodInsnNode) n;
                break;
            }
        }
        require(saveCall != null, owner + ".load saveSync() call missing");
        AbstractInsnNode al0 = prevReal(saveCall);
        // Track whether file existed at entry in local slot after all existing locals,
        // and keep that slot live as INTEGER across every StackMapTable frame in load().
        int existedVar = 10;
        require(loadM.maxLocals <= existedVar, owner + ".load maxLocals=" + loadM.maxLocals + " >= " + existedVar);
        for (AbstractInsnNode n : loadM.instructions.toArray()) {
            if (n instanceof FrameNode fn) {
                padFrameLocal(fn, existedVar, INTEGER);
            }
        }
        InsnList entry = new InsnList();
        entry.add(new VarInsnNode(ALOAD, 0));
        entry.add(new FieldInsnNode(GETFIELD, owner, "path", "Ljava/nio/file/Path;"));
        entry.add(new InsnNode(ICONST_0));
        entry.add(new TypeInsnNode(ANEWARRAY, "java/nio/file/LinkOption"));
        entry.add(new MethodInsnNode(INVOKESTATIC, "java/nio/file/Files", "exists", "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
        entry.add(new VarInsnNode(ISTORE, existedVar));
        loadM.instructions.insert(entry);

        // Replace `aload 0; invokevirtual saveSync()V` with `aload 0; iload existedVar; invokevirtual oalgo$saveIfChanged(Z)V`
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ILOAD, existedVar));
        call.add(new MethodInsnNode(INVOKESPECIAL, owner, "oalgo$saveIfChanged", "(Z)V", false));
        loadM.instructions.insertBefore(saveCall, call);
        loadM.instructions.remove(saveCall);

        // private void oalgo$saveIfChanged(boolean existed): skip saveSync only if existed && properties.keySet().size() == map.size()
        // Note: if any invalid key was skipped/failed, properties.size() != map.size() (or new defaults added -> map.size() > properties.size())
        MethodNode sc = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$saveIfChanged", "(Z)V", null, null);
        LabelNode lSave = new LabelNode();
        sc.instructions.add(new VarInsnNode(ILOAD, 1));
        sc.instructions.add(new JumpInsnNode(IFEQ, lSave));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new FieldInsnNode(GETFIELD, owner, "properties", "Lde/maxhenkel/sound_physics_remastered/configbuilder/CommentedProperties;"));
        sc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "de/maxhenkel/sound_physics_remastered/configbuilder/CommentedProperties", "keySet", "()Ljava/util/Set;", false));
        sc.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new FieldInsnNode(GETFIELD, owner, mapField, "Ljava/util/Map;"));
        sc.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        sc.instructions.add(new JumpInsnNode(IF_ICMPNE, lSave));
        sc.instructions.add(new InsnNode(RETURN));
        sc.instructions.add(lSave);
        sc.instructions.add(new FrameNode(F_NEW, 2, new Object[]{owner, INTEGER}, 0, new Object[]{}));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "saveSync", "()V", false));
        sc.instructions.add(new InsnNode(RETURN));
        cn.methods.add(sc);
    }

    // =========================================================================
    // 14. VoiceChat: SoundRateConfig + SoundRateManager (skip 305 KB rewrite + int fast path)
    // =========================================================================
    static byte[] patchSoundRateConfig(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode loadM = reqMethod(cn, "load", "()V");
        if (check) return new byte[0];

        skipRedundantSaveSync(cn, loadM, SRC_CFG, "soundRateConfig");

        // public int oalgo$getMaxCountInt(Identifier id)
        MethodNode gm = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$getMaxCountInt", "(L" + ID + ";)I", null, null);
        LabelNode lDef = new LabelNode();
        LabelNode lRet = new LabelNode();
        gm.instructions.add(new VarInsnNode(ALOAD, 0));
        gm.instructions.add(new FieldInsnNode(GETFIELD, SRC_CFG, "soundRateConfig", "Ljava/util/Map;"));
        gm.instructions.add(new VarInsnNode(ALOAD, 1));
        gm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        gm.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        gm.instructions.add(new VarInsnNode(ASTORE, 2));
        gm.instructions.add(new VarInsnNode(ALOAD, 2));
        gm.instructions.add(new JumpInsnNode(IFNULL, lDef));
        gm.instructions.add(new VarInsnNode(ALOAD, 2));
        gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        gm.instructions.add(new VarInsnNode(ISTORE, 3));
        gm.instructions.add(new VarInsnNode(ILOAD, 3));
        gm.instructions.add(new InsnNode(ICONST_M1));
        gm.instructions.add(new JumpInsnNode(IF_ICMPLE, lDef));
        gm.instructions.add(new VarInsnNode(ILOAD, 3));
        gm.instructions.add(new InsnNode(IRETURN));
        gm.instructions.add(lDef);
        gm.instructions.add(new FrameNode(F_NEW, 2, new Object[]{SRC_CFG, ID}, 0, new Object[]{}));
        gm.instructions.add(new LdcInsnNode(Integer.valueOf(Integer.MAX_VALUE)));
        gm.instructions.add(lRet);
        gm.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(gm);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    static byte[] patchSoundRateManager(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = reqMethod(cn, "incrementAndCheckLimit", "(L" + ID + ";)Z");
        MethodInsnNode call = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (isMethodCall(n, INVOKEVIRTUAL, SRC_CFG, "getMaxCount", "(L" + ID + ";)Ljava/lang/Integer;")) {
                call = (MethodInsnNode) n;
                break;
            }
        }
        require(call != null, "SoundRateManager getMaxCount call missing");
        if (check) return new byte[0];

        AbstractInsnNode unbox = nextReal(call);
        require(isMethodCall(unbox, INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I"), "SoundRateManager intValue missing");
        mn.instructions.set(call, new MethodInsnNode(INVOKEVIRTUAL, SRC_CFG, "oalgo$getMaxCountInt", "(L" + ID + ";)I", false));
        mn.instructions.remove(unbox);
        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 15. VoiceChat: ReflectedAudio (ArrayList + cached evalDir + primitive sum)
    // =========================================================================
    static byte[] patchReflectedAudio(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode initM = reqMethod(cn, "<init>", "(DL" + ID + ";)V");
        MethodNode shouldM = reqMethod(cn, "shouldEvaluateDirection", "()Z");
        MethodNode addDirM = reqMethod(cn, "addDirectAirspace", "(L" + VEC3 + ";)V");
        MethodNode evalPosM = reqMethod(cn, "evaluateSoundPosition", "(L" + VEC3 + ";L" + VEC3 + ";)L" + VEC3 + ";");
        if (check) return new byte[0];

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$evalDir", "Z", null, null));

        // LinkedList -> ArrayList and compute oalgo$evalDir in <init>
        for (AbstractInsnNode n : initM.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && "java/util/LinkedList".equals(ti.desc)) {
                ti.desc = "java/util/ArrayList";
            } else if (n instanceof MethodInsnNode mi && "java/util/LinkedList".equals(mi.owner)) {
                mi.owner = "java/util/ArrayList";
            }
        }
        shouldM.name = "oalgo$computeShouldEvaluateDirection";
        shouldM.access = (shouldM.access & ~ACC_PUBLIC) | ACC_PRIVATE;
        AbstractInsnNode ret = initM.instructions.getLast();
        while (ret != null && ret.getOpcode() != RETURN) ret = ret.getPrevious();
        InsnList initEval = new InsnList();
        initEval.add(new VarInsnNode(ALOAD, 0));
        initEval.add(new VarInsnNode(ALOAD, 0));
        initEval.add(new MethodInsnNode(INVOKESPECIAL, RA, "oalgo$computeShouldEvaluateDirection", "()Z", false));
        initEval.add(new FieldInsnNode(PUTFIELD, RA, "oalgo$evalDir", "Z"));
        initM.instructions.insertBefore(ret, initEval);

        MethodNode cachedShould = new MethodNode(ACC_PUBLIC, "shouldEvaluateDirection", "()Z", null, null);
        cachedShould.instructions.add(new VarInsnNode(ALOAD, 0));
        cachedShould.instructions.add(new FieldInsnNode(GETFIELD, RA, "oalgo$evalDir", "Z"));
        cachedShould.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(cachedShould);

        // Skip addDirectAirspace when !oalgo$evalDir
        LabelNode lDoDir = new LabelNode();
        InsnList gd = new InsnList();
        gd.add(new VarInsnNode(ALOAD, 0));
        gd.add(new FieldInsnNode(GETFIELD, RA, "oalgo$evalDir", "Z"));
        gd.add(new JumpInsnNode(IFNE, lDoDir));
        gd.add(new InsnNode(RETURN));
        gd.add(lDoDir);
        gd.add(new FrameNode(F_NEW, 2, new Object[]{RA, VEC3}, 0, new Object[]{}));
        addDirM.instructions.insert(gd);

        // Rewrite evaluateSoundPosition() with primitive double sx, sy, sz accumulator (0 Vec3 allocs in loop!)
        InsnList ei = new InsnList();
        LabelNode lNull = new LabelNode();
        LabelNode lNoDirect = new LabelNode();
        LabelNode lHaveBase = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopDone = new LabelNode();
        LabelNode lLenOk = new LabelNode();
        // locals: 0=this, 1=soundPos, 2=playerPos, 3=sx(D), 5=sy(D), 7=sz(D), 9=i, 10=list, 11=size, 12=entry, 13=dist(D), 15=w(D), 17=v(Vec3), 18=vlen(D)
        ei.add(new VarInsnNode(ALOAD, 0));
        ei.add(new FieldInsnNode(GETFIELD, RA, "oalgo$evalDir", "Z"));
        ei.add(new JumpInsnNode(IFEQ, lNull));
        ei.add(new VarInsnNode(ALOAD, 0));
        ei.add(new FieldInsnNode(GETFIELD, RA, "airspaceDirections", "Ljava/util/List;"));
        ei.add(new VarInsnNode(ASTORE, 10));
        ei.add(new VarInsnNode(ALOAD, 10));
        ei.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        ei.add(new JumpInsnNode(IFNE, lNull));

        ei.add(new VarInsnNode(ALOAD, 0));
        ei.add(new FieldInsnNode(GETFIELD, RA, "directDirection", "Ljava/util/Map$Entry;"));
        ei.add(new JumpInsnNode(IFNULL, lNoDirect));
        ei.add(new VarInsnNode(ALOAD, 0));
        ei.add(new FieldInsnNode(GETFIELD, RA, "directDirection", "Ljava/util/Map$Entry;"));
        ei.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ei.add(new TypeInsnNode(CHECKCAST, VEC3));
        ei.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "normalize", "()L" + VEC3 + ";", false));
        ei.add(new VarInsnNode(ASTORE, 17));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ei.add(new VarInsnNode(DSTORE, 3));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ei.add(new VarInsnNode(DSTORE, 5));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ei.add(new VarInsnNode(DSTORE, 7));
        ei.add(new JumpInsnNode(GOTO, lHaveBase));

        ei.add(lNoDirect);
        ei.add(new FrameNode(F_NEW, 11, new Object[]{RA, VEC3, VEC3, TOP, TOP, TOP, TOP, TOP, TOP, TOP, "java/util/List"}, 0, new Object[]{}));
        ei.add(new InsnNode(DCONST_0));
        ei.add(new VarInsnNode(DSTORE, 3));
        ei.add(new InsnNode(DCONST_0));
        ei.add(new VarInsnNode(DSTORE, 5));
        ei.add(new InsnNode(DCONST_0));
        ei.add(new VarInsnNode(DSTORE, 7));

        ei.add(lHaveBase);
        ei.add(new FrameNode(F_NEW, 8, new Object[]{RA, VEC3, VEC3, DOUBLE, DOUBLE, DOUBLE, TOP, "java/util/List"}, 0, new Object[]{}));
        ei.add(new InsnNode(ICONST_0));
        ei.add(new VarInsnNode(ISTORE, 9));
        ei.add(new VarInsnNode(ALOAD, 10));
        ei.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ei.add(new VarInsnNode(ISTORE, 11));

        Object[] fLoop = new Object[]{RA, VEC3, VEC3, DOUBLE, DOUBLE, DOUBLE, INTEGER, "java/util/List", INTEGER};
        ei.add(lLoop);
        ei.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        ei.add(new VarInsnNode(ILOAD, 9));
        ei.add(new VarInsnNode(ILOAD, 11));
        ei.add(new JumpInsnNode(IF_ICMPGE, lLoopDone));
        ei.add(new VarInsnNode(ALOAD, 10));
        ei.add(new VarInsnNode(ILOAD, 9));
        ei.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ei.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        ei.add(new VarInsnNode(ASTORE, 12));
        ei.add(new VarInsnNode(ALOAD, 12));
        ei.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ei.add(new TypeInsnNode(CHECKCAST, "java/lang/Double"));
        ei.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        ei.add(new VarInsnNode(DSTORE, 13));
        ei.add(new VarInsnNode(DLOAD, 13));
        ei.add(new InsnNode(DCONST_0));
        ei.add(new InsnNode(DCMPG));
        ei.add(new JumpInsnNode(IFLE, lNull));
        ei.add(new InsnNode(DCONST_1));
        ei.add(new VarInsnNode(DLOAD, 13));
        ei.add(new VarInsnNode(DLOAD, 13));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DDIV));
        ei.add(new VarInsnNode(DSTORE, 15));
        ei.add(new VarInsnNode(ALOAD, 12));
        ei.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ei.add(new TypeInsnNode(CHECKCAST, VEC3));
        ei.add(new VarInsnNode(ASTORE, 17));
        // inline normalize: len = sqrt(x*x+y*y+z*z); scale = (len < 1e-4) ? 0.0 : w / len
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ei.add(new InsnNode(DUP2));
        ei.add(new InsnNode(DMUL));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ei.add(new InsnNode(DUP2));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ei.add(new InsnNode(DUP2));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        ei.add(new VarInsnNode(DSTORE, 18));
        LabelNode lTiny = new LabelNode();
        ei.add(new VarInsnNode(DLOAD, 18));
        ei.add(new LdcInsnNode(1.0E-4d));
        ei.add(new InsnNode(DCMPL));
        ei.add(new JumpInsnNode(IFLT, lTiny));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new VarInsnNode(DLOAD, 18));
        ei.add(new InsnNode(DDIV));
        ei.add(new VarInsnNode(DSTORE, 15));
        ei.add(new VarInsnNode(DLOAD, 3));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(DSTORE, 3));
        ei.add(new VarInsnNode(DLOAD, 5));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(DSTORE, 5));
        ei.add(new VarInsnNode(DLOAD, 7));
        ei.add(new VarInsnNode(ALOAD, 17));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(DSTORE, 7));
        ei.add(lTiny);
        ei.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        ei.add(new IincInsnNode(9, 1));
        ei.add(new JumpInsnNode(GOTO, lLoop));

        ei.add(lLoopDone);
        ei.add(new FrameNode(F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        // len = sqrt(sx*sx+sy*sy+sz*sz); if (len < 1e-4) return null; else dir = s/len, scale by soundPos.distanceTo(playerPos) + playerPos
        ei.add(new VarInsnNode(DLOAD, 3));
        ei.add(new InsnNode(DUP2));
        ei.add(new InsnNode(DMUL));
        ei.add(new VarInsnNode(DLOAD, 5));
        ei.add(new InsnNode(DUP2));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(DLOAD, 7));
        ei.add(new InsnNode(DUP2));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        ei.add(new VarInsnNode(DSTORE, 18));
        ei.add(new VarInsnNode(DLOAD, 18));
        ei.add(new LdcInsnNode(1.0E-4d));
        ei.add(new InsnNode(DCMPL));
        ei.add(new JumpInsnNode(IFGE, lLenOk));
        ei.add(lNull);
        ei.add(new FrameNode(F_NEW, 3, new Object[]{RA, VEC3, VEC3}, 0, new Object[]{}));
        ei.add(new InsnNode(ACONST_NULL));
        ei.add(new InsnNode(ARETURN));
        ei.add(lLenOk);
        ei.add(new FrameNode(F_NEW, 16, new Object[]{
            RA, VEC3, VEC3, DOUBLE, DOUBLE, DOUBLE, INTEGER, "java/util/List", INTEGER,
            TOP, TOP, TOP, TOP, TOP, TOP, DOUBLE
        }, 0, new Object[]{}));
        // scale = soundPos.distanceTo(playerPos) / len
        ei.add(new VarInsnNode(ALOAD, 1));
        ei.add(new VarInsnNode(ALOAD, 2));
        ei.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "distanceTo", "(L" + VEC3 + ";)D", false));
        ei.add(new VarInsnNode(DLOAD, 18));
        ei.add(new InsnNode(DDIV));
        ei.add(new VarInsnNode(DSTORE, 15));
        ei.add(new TypeInsnNode(NEW, VEC3));
        ei.add(new InsnNode(DUP));
        ei.add(new VarInsnNode(ALOAD, 2));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        ei.add(new VarInsnNode(DLOAD, 3));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(ALOAD, 2));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        ei.add(new VarInsnNode(DLOAD, 5));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new VarInsnNode(ALOAD, 2));
        ei.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        ei.add(new VarInsnNode(DLOAD, 7));
        ei.add(new VarInsnNode(DLOAD, 15));
        ei.add(new InsnNode(DMUL));
        ei.add(new InsnNode(DADD));
        ei.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        ei.add(new InsnNode(ARETURN));
        evalPosM.instructions = ei;
        evalPosM.tryCatchBlocks.clear();
        evalPosM.localVariables = null;

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // =========================================================================
    // 16. VoiceChat: ClonedClientLevel & ClonedLevelChunk (bounds + slim init)
    // =========================================================================
    static byte[] patchClonedClientLevel(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode initM = reqMethod(cn, "<init>", "(L" + CL + ";L" + BP + ";JI)V");
        if (check) return new byte[0];

        // Rewrite <init> to write directly into oalgo$grid (0 per-chunk ChunkPos alloc, 0 HashMap populate/entrySet copy)
        // and use slim ClonedLevelChunk(Level, ClonedLevelHeightAccessor, ChunkPos, LevelChunkSection[]) constructor!
        InsnList il = new InsnList();
        LabelNode lOuter = new LabelNode();
        LabelNode lOuterDone = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lInnerDone = new LabelNode();
        LabelNode lNext = new LabelNode();
        // locals: 0=this, 1=lvl, 2=origin, 3=tick(J), 5=range, 6=chunkSrc, 7=ha, 8=ocx, 9=ocz, 10=side, 11=minCX, 12=minCZ, 13=grid, 14=dx, 15=dz, 16=lc
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CL, "getChunkSource", "()L" + CCC + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new TypeInsnNode(NEW, CLHA));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESPECIAL, CLHA, "<init>", "(L" + LVL + ";)V", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "getX", "()I", false));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "getZ", "()I", false));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 12));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IMUL));
        il.add(new TypeInsnNode(ANEWARRAY, CLC));
        il.add(new VarInsnNode(ASTORE, 13));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(lOuter);
        Object[] fO = {CCL, CL, BP, LONG, INTEGER, CCC, CLHA, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "[L" + CLC + ";", INTEGER};
        il.add(new FrameNode(F_NEW, fO.length, fO, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IF_ICMPGE, lOuterDone));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 15));
        il.add(lInner);
        Object[] fI = {CCL, CL, BP, LONG, INTEGER, CCC, CLHA, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "[L" + CLC + ";", INTEGER, INTEGER};
        il.add(new FrameNode(F_NEW, fI.length, fI, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IF_ICMPGE, lInnerDone));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CCC, "getChunk", "(IIZ)L" + LC + ";", false));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new JumpInsnNode(IFNULL, lNext));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new InsnNode(IADD));
        il.add(new TypeInsnNode(NEW, CLC));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LC, "getPos", "()L" + CP + ";", false));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LC, "getSections", "()[L" + LCS + ";", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, CLC, "<init>", "(L" + LVL + ";L" + CLHA + ";L" + CP + ";[L" + LCS + ";)V", false));
        il.add(new InsnNode(AASTORE));
        il.add(lNext);
        il.add(new FrameNode(F_NEW, fI.length, fI, 0, new Object[]{}));
        il.add(new IincInsnNode(15, 1));
        il.add(new JumpInsnNode(GOTO, lInner));
        il.add(lInnerDone);
        il.add(new FrameNode(F_NEW, fO.length, fO, 0, new Object[]{}));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(GOTO, lOuter));
        il.add(lOuterDone);
        Object[] fEnd = {CCL, CL, BP, LONG, INTEGER, CCC, CLHA, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "[L" + CLC + ";"};
        il.add(new FrameNode(F_NEW, fEnd.length, fEnd, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "heightAccessor", "L" + CLHA + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "clonedLevelOrigin", "L" + BP + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(LLOAD, 3));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "clonedLevelTick", "J"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(NEW, "java/util/HashMap"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "clonedLevelChunks", "Ljava/util/HashMap;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "oalgo$grid", "[L" + CLC + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "oalgo$minCX", "I"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "oalgo$minCZ", "I"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new FieldInsnNode(PUTFIELD, CCL, "oalgo$side", "I"));
        il.add(new InsnNode(RETURN));
        initM.instructions = il;
        initM.tryCatchBlocks.clear();
        initM.localVariables = null;

        // Bounds getters for SoundPhysics.oalgo$clampToClone
        String[][] bGetters = {
            {"oalgo$getMinX", "oalgo$minCX", "0"},
            {"oalgo$getMinZ", "oalgo$minCZ", "0"},
            {"oalgo$getMaxX", "oalgo$minCX", "1"},
            {"oalgo$getMaxZ", "oalgo$minCZ", "1"},
        };
        for (String[] bg : bGetters) {
            MethodNode gm = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, bg[0], "()I", null, null);
            gm.instructions.add(new VarInsnNode(ALOAD, 0));
            gm.instructions.add(new FieldInsnNode(GETFIELD, CCL, bg[1], "I"));
            if ("1".equals(bg[2])) {
                gm.instructions.add(new VarInsnNode(ALOAD, 0));
                gm.instructions.add(new FieldInsnNode(GETFIELD, CCL, "oalgo$side", "I"));
                gm.instructions.add(new InsnNode(IADD));
            }
            gm.instructions.add(new InsnNode(ICONST_4));
            gm.instructions.add(new InsnNode(ISHL));
            gm.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(gm);
        }
        MethodNode maxY = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, "oalgo$getMaxY", "()I", null, null);
        maxY.instructions.add(new VarInsnNode(ALOAD, 0));
        maxY.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "getMinY", "()I", false));
        maxY.instructions.add(new VarInsnNode(ALOAD, 0));
        maxY.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CCL, "getHeight", "()I", false));
        maxY.instructions.add(new InsnNode(IADD));
        maxY.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(maxY);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    static byte[] patchClonedLevelChunk(byte[] raw, boolean check) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        if (check) return new byte[0];

        // Shared static empty read-only tick containers (eliminates 4x Heightmap + PackedTicks + 2x ArrayList + 2x LevelChunkTicks per chunk!)
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$EMPTY_PACKED", "L" + PACKED_TICKS + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$EMPTY_BLOCK_TICKS", "L" + LCT + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$EMPTY_FLUID_TICKS", "L" + LCT + ";", null, null));
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, PACKED_TICKS));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        cl.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        cl.add(new MethodInsnNode(INVOKESPECIAL, PACKED_TICKS, "<init>", "(Ljava/util/List;Ljava/util/List;)V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, CLC, "oalgo$EMPTY_PACKED", "L" + PACKED_TICKS + ";"));
        cl.add(new TypeInsnNode(NEW, LCT));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, LCT, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, CLC, "oalgo$EMPTY_BLOCK_TICKS", "L" + LCT + ";"));
        cl.add(new TypeInsnNode(NEW, LCT));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, LCT, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, CLC, "oalgo$EMPTY_FLUID_TICKS", "L" + LCT + ";"));
        appendClinit(cn, cl);

        // New slim constructor sharing parent ClonedLevelHeightAccessor
        MethodNode slim = new MethodNode(ACC_PUBLIC, "<init>", "(L" + LVL + ";L" + CLHA + ";L" + CP + ";[L" + LCS + ";)V", null, null);
        InsnList si = slim.instructions;
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new VarInsnNode(ALOAD, 3));
        si.add(new InsnNode(ACONST_NULL));
        si.add(new VarInsnNode(ALOAD, 2));
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "palettedContainerFactory", "()Lnet/minecraft/world/level/chunk/PalettedContainerFactory;", false));
        si.add(new InsnNode(LCONST_0));
        si.add(new VarInsnNode(ALOAD, 4));
        si.add(new InsnNode(ACONST_NULL));
        si.add(new MethodInsnNode(INVOKESPECIAL, CA, "<init>",
            "(L" + CP + ";Lnet/minecraft/world/level/chunk/UpgradeData;Lnet/minecraft/world/level/LevelHeightAccessor;"
            + "Lnet/minecraft/world/level/chunk/PalettedContainerFactory;J[L" + LCS + ";Lnet/minecraft/world/level/levelgen/blending/BlendingData;)V", false));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new FieldInsnNode(GETSTATIC, CLC, "oalgo$EMPTY_PACKED", "L" + PACKED_TICKS + ";"));
        si.add(new FieldInsnNode(PUTFIELD, CLC, "packedTicks", "L" + PACKED_TICKS + ";"));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new FieldInsnNode(GETSTATIC, CLC, "oalgo$EMPTY_BLOCK_TICKS", "L" + LCT + ";"));
        si.add(new FieldInsnNode(PUTFIELD, CLC, "blockTicks", "L" + LCT + ";"));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new FieldInsnNode(GETSTATIC, CLC, "oalgo$EMPTY_FLUID_TICKS", "L" + LCT + ";"));
        si.add(new FieldInsnNode(PUTFIELD, CLC, "fluidTicks", "L" + LCT + ";"));
        si.add(new InsnNode(RETURN));
        cn.methods.add(slim);

        addMarker(cn);
        return writeAndVerify(cn);
    }

    // Helper: fix evaluateEnvironment rayCast clamping cleanly without double-insert bug
    static void clampPrimaryAndBounceRays(MethodNode evalM) {
        for (AbstractInsnNode n : evalM.instructions.toArray()) {
            if (isMethodCall(n, INVOKESTATIC, RCU, "rayCast",
                "(L" + BG + ";L" + VEC3 + ";L" + VEC3 + ";L" + BP + ";)L" + BHR + ";")) {
                AbstractInsnNode ignoreP = prevReal(n);
                AbstractInsnNode endP = prevReal(ignoreP);
                AbstractInsnNode startP = prevReal(endP);
                AbstractInsnNode proxyCall = prevReal(startP);
                if (isMethodCall(proxyCall, INVOKESTATIC, SP, "getLevelProxy", "()L" + CLP + ";")
                    && startP instanceof VarInsnNode vs && vs.getOpcode() == ALOAD
                    && endP instanceof VarInsnNode ve && ve.getOpcode() == ALOAD) {
                    // Insert: store proxy to 69, push proxy, start, (clamp(proxy, start, end)), ignore
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(ASTORE, 69));
                    pre.add(new VarInsnNode(ALOAD, 69));
                    evalM.instructions.insert(proxyCall, pre);
                    InsnList clamp = new InsnList();
                    clamp.add(new VarInsnNode(ALOAD, 69));
                    clamp.add(new VarInsnNode(ALOAD, vs.var));
                    clamp.add(new VarInsnNode(ALOAD, ve.var));
                    clamp.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$clampToClone",
                        "(L" + CLP + ";L" + VEC3 + ";L" + VEC3 + ";)L" + VEC3 + ";", false));
                    evalM.instructions.insertBefore(endP, clamp);
                    evalM.instructions.remove(endP);
                }
            }
        }
    }

    static byte[] dispatch(String rel, byte[] raw, boolean check) throws Exception {
        return switch (rel) {
            case OGG_MIXIN + ".class" -> patchOggAudioStreamMixin(raw, check);
            case APS + ".class" -> patchAirPocketScanner(raw, check);
            case ASE + ".class" -> patchAmbientSoundEngine(raw, check);
            case BIOME_AREA + ".class" -> patchBiomeArea(raw, check);
            case SCISSOR + ".class" -> patchScissorStackMixin(raw, check);
            case VC_SM + ".class" -> patchVoiceChatSoundManager(raw, check);
            case SP + ".class" -> patchSoundPhysicsClean(raw, check);
            case SRC_MIXIN + ".class" -> patchSourceMixin(raw, check);
            case SP_AC + ".class" -> patchSpAudioChannel(raw, check);
            case SP_SVC + ".class" -> patchSimpleVoiceChatPlugin(raw, check);
            case RCU + ".class" -> patchRaycastUtils(raw, check);
            case TP + ".class" -> patchTaskProfiler(raw, check);
            case LAU + ".class" -> patchLevelAccessUtils(raw, check);
            case BSCB + ".class" -> patchBlockSoundConfigBase(raw, check);
            case SRC_CFG + ".class" -> patchSoundRateConfig(raw, check);
            case SRM + ".class" -> patchSoundRateManager(raw, check);
            case RA + ".class" -> patchReflectedAudio(raw, check);
            case CCL + ".class" -> patchClonedClientLevel(raw, check);
            case CLC + ".class" -> patchClonedLevelChunk(raw, check);
            default -> throw new IllegalArgumentException("Unexpected target class: " + rel);
        };
    }

    static byte[] patchSoundPhysicsClean(byte[] raw, boolean check) throws Exception {
        // Per-context EFX + profiler/log guards + Fibonacci cache + Math.exp hoist + clone AABB clamp.
        ClassNode cn = readClass(raw);
        if (hasField(cn, MARKER)) return null;
        MethodNode initM = reqMethod(cn, "init", "()V");
        MethodNode procM = reqMethod(cn, "processSound", "(IDDDLnet/minecraft/sounds/SoundSource;L" + ID + ";F)L" + VEC3 + ";");
        MethodNode evalM = reqMethod(cn, "evaluateEnvironment", "(IDDDLnet/minecraft/sounds/SoundSource;L" + ID + ";F)L" + VEC3 + ";");
        MethodNode occM = reqMethod(cn, "runOcclusion", "(L" + VEC3 + ";L" + VEC3 + ";)D");
        MethodNode calcOccM = reqMethod(cn, "calculateOcclusion", "(L" + VEC3 + ";L" + VEC3 + ";Lnet/minecraft/sounds/SoundSource;L" + ID + ";)D");
        MethodNode isAmbM = reqMethod(cn, "isAmbientSound", "(L" + ID + ";)Z");
        MethodNode dbgM = reqMethod(cn, "oalgo$debugLogging", "()Z");
        MethodNode perfM = reqMethod(cn, "oalgo$performanceLogging", "()Z");
        MethodNode occLogM = reqMethod(cn, "oalgo$occlusionLogging", "()Z");
        reqMethod(cn, "setupEFX", "()V");
        reqMethod(cn, "syncReverbParams", "()V");
        reqMethod(cn, "setEnvironment", "(IFFFFFFFFFF)V");
        if (check) return new byte[0];

        dbgM.access = (dbgM.access & ~ACC_PRIVATE) | ACC_PUBLIC;
        perfM.access = (perfM.access & ~ACC_PRIVATE) | ACC_PUBLIC;
        occLogM.access = (occLogM.access & ~ACC_PRIVATE) | ACC_PUBLIC;

        addEfxAccessors(cn);

        // init()
        {
            InsnList il = new InsnList();
            LabelNode lMcOk = new LabelNode();
            LabelNode lPrOk = new LabelNode();
            il.add(new LdcInsnNode("Initializing Sound Physics"));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "log", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, SP, "setupEFX", "()V", false));
            il.add(new LdcInsnNode("EFX ready"));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new MethodInsnNode(INVOKESTATIC, LOGGERS, "log", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
            il.add(new FieldInsnNode(GETSTATIC, SP, "minecraft", "Lnet/minecraft/client/Minecraft;"));
            il.add(new JumpInsnNode(IFNONNULL, lMcOk));
            il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            il.add(new FieldInsnNode(PUTSTATIC, SP, "minecraft", "Lnet/minecraft/client/Minecraft;"));
            il.add(lMcOk);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, SP, "profiler", "L" + TP + ";"));
            il.add(new JumpInsnNode(IFNONNULL, lPrOk));
            il.add(new TypeInsnNode(NEW, TP));
            il.add(new InsnNode(DUP));
            il.add(new LdcInsnNode("Sound Physics"));
            il.add(new MethodInsnNode(INVOKESPECIAL, TP, "<init>", "(Ljava/lang/String;)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, SP, "profiler", "L" + TP + ";"));
            il.add(lPrOk);
            il.add(new FrameNode(F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            initM.instructions = il;
            initM.tryCatchBlocks.clear();
            initM.localVariables = null;
        }

        cn.methods.removeIf(m -> "setupEFX".equals(m.name) && "()V".equals(m.desc));
        cn.methods.add(buildSetupEFX());
        cn.methods.removeIf(m -> "syncReverbParams".equals(m.name) && "()V".equals(m.desc));
        cn.methods.add(buildSyncReverbParams());
        cn.methods.removeIf(m -> "setEnvironment".equals(m.name) && "(IFFFFFFFFFF)V".equals(m.desc));
        cn.methods.add(buildSetEnvironment());

        // processSound profiler guard
        {
            AbstractInsnNode getProf = null, profCall = null, finishCall = null, onTallyCall = null;
            for (AbstractInsnNode n : procM.instructions.toArray()) {
                if (isMethodCall(n, INVOKEVIRTUAL, TP, "profile", "()L" + TP + "$TaskProfilerHandle;")) {
                    profCall = n;
                    getProf = prevReal(n);
                } else if (isMethodCall(n, INVOKEVIRTUAL, TP + "$TaskProfilerHandle", "finish", "()V")) {
                    finishCall = n;
                } else if (isMethodCall(n, INVOKEVIRTUAL, TP, "onTally", "(Ljava/lang/Runnable;)V")) {
                    onTallyCall = n;
                }
            }
            require(getProf != null && finishCall != null && onTallyCall != null, "processSound profiler hooks missing");
            AbstractInsnNode stHandle = nextReal(profCall);
            LabelNode lProf = new LabelNode();
            LabelNode lAfterP = new LabelNode();
            InsnList pStart = new InsnList();
            pStart.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$performanceLogging", "()Z", false));
            pStart.add(new JumpInsnNode(IFNE, lProf));
            pStart.add(new InsnNode(ACONST_NULL));
            pStart.add(new JumpInsnNode(GOTO, lAfterP));
            pStart.add(lProf);
            pStart.add(new FrameNode(F_NEW, 7, new Object[]{
                INTEGER, DOUBLE, DOUBLE, DOUBLE, "net/minecraft/sounds/SoundSource", ID, FLOAT
            }, 0, new Object[]{}));
            procM.instructions.insertBefore(getProf, pStart);
            procM.instructions.insertBefore(stHandle, lAfterP);
            procM.instructions.insertBefore(stHandle, new FrameNode(F_NEW, 7, new Object[]{
                INTEGER, DOUBLE, DOUBLE, DOUBLE, "net/minecraft/sounds/SoundSource", ID, FLOAT
            }, 1, new Object[]{TP + "$TaskProfilerHandle"}));

            AbstractInsnNode al10 = prevReal(finishCall);
            LabelNode lSkipTally = new LabelNode();
            InsnList pEnd = new InsnList();
            pEnd.add(new VarInsnNode(ALOAD, 10));
            pEnd.add(new JumpInsnNode(IFNULL, lSkipTally));
            procM.instructions.insertBefore(al10, pEnd);
            procM.instructions.insert(onTallyCall, new FrameNode(F_NEW, 9, new Object[]{
                INTEGER, DOUBLE, DOUBLE, DOUBLE, "net/minecraft/sounds/SoundSource", ID, FLOAT,
                TP + "$TaskProfilerHandle", VEC3
            }, 0, new Object[]{}));
            procM.instructions.insert(onTallyCall, lSkipTally);
        }

        // isAmbientSound
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
            il.add(new LdcInsnNode("ambient."));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            il.add(new InsnNode(IRETURN));
            isAmbM.instructions = il;
            isAmbM.tryCatchBlocks.clear();
            isAmbM.localVariables = null;
        }

        // calculateOcclusion: BLOCK_PATTERN + 8-corner Vec3 add(DDD)
        {
            for (AbstractInsnNode n : calcOccM.instructions.toArray()) {
                if (isField(n, GETSTATIC, SP, "BLOCK_PATTERN")) {
                    AbstractInsnNode al3 = nextReal(n);
                    AbstractInsnNode toStr = nextReal(al3);
                    AbstractInsnNode matcher = nextReal(toStr);
                    AbstractInsnNode matches = nextReal(matcher);
                    require(isMethodCall(matches, INVOKEVIRTUAL, "java/util/regex/Matcher", "matches", "()Z"),
                        "calculateOcclusion BLOCK_PATTERN mismatch");
                    calcOccM.instructions.set(n, new VarInsnNode(ALOAD, 3));
                    calcOccM.instructions.set(al3, new MethodInsnNode(INVOKESTATIC, SP, "oalgo$matchesBlockPattern", "(L" + ID + ";)Z", false));
                    calcOccM.instructions.remove(toStr);
                    calcOccM.instructions.remove(matcher);
                    calcOccM.instructions.remove(matches);
                } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && VEC3.equals(ti.desc)) {
                    AbstractInsnNode cur = ti;
                    AbstractInsnNode scaleCall = null;
                    for (int k = 0; k < 16 && cur != null; k++, cur = nextReal(cur)) {
                        if (isMethodCall(cur, INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";")) {
                            scaleCall = cur;
                            break;
                        }
                    }
                    if (scaleCall != null) {
                        AbstractInsnNode st12 = nextReal(scaleCall);
                        AbstractInsnNode a0 = nextReal(st12);
                        AbstractInsnNode a12a = nextReal(a0);
                        AbstractInsnNode add1 = nextReal(a12a);
                        AbstractInsnNode a1 = nextReal(add1);
                        AbstractInsnNode a12b = nextReal(a1);
                        AbstractInsnNode add2 = nextReal(a12b);
                        if (st12 instanceof VarInsnNode vst && vst.getOpcode() == ASTORE && vst.var == 12
                            && isMethodCall(add1, INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";")
                            && isMethodCall(add2, INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";")) {
                            InsnList repl = new InsnList();
                            repl.add(new VarInsnNode(ALOAD, 0));
                            repl.add(new VarInsnNode(ILOAD, 9));
                            repl.add(new InsnNode(I2D));
                            repl.add(new VarInsnNode(DLOAD, 5));
                            repl.add(new InsnNode(DMUL));
                            repl.add(new VarInsnNode(ILOAD, 10));
                            repl.add(new InsnNode(I2D));
                            repl.add(new VarInsnNode(DLOAD, 5));
                            repl.add(new InsnNode(DMUL));
                            repl.add(new VarInsnNode(ILOAD, 11));
                            repl.add(new InsnNode(I2D));
                            repl.add(new VarInsnNode(DLOAD, 5));
                            repl.add(new InsnNode(DMUL));
                            repl.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
                            repl.add(new VarInsnNode(ALOAD, 1));
                            repl.add(new VarInsnNode(ILOAD, 9));
                            repl.add(new InsnNode(I2D));
                            repl.add(new VarInsnNode(DLOAD, 5));
                            repl.add(new InsnNode(DMUL));
                            repl.add(new VarInsnNode(ILOAD, 10));
                            repl.add(new InsnNode(I2D));
                            repl.add(new VarInsnNode(DLOAD, 5));
                            repl.add(new InsnNode(DMUL));
                            repl.add(new VarInsnNode(ILOAD, 11));
                            repl.add(new InsnNode(I2D));
                            repl.add(new VarInsnNode(DLOAD, 5));
                            repl.add(new InsnNode(DMUL));
                            repl.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "add", "(DDD)L" + VEC3 + ";", false));
                            AbstractInsnNode stop = nextReal(add2);
                            AbstractInsnNode del = ti;
                            while (del != stop) {
                                AbstractInsnNode nx = del.getNext();
                                calcOccM.instructions.remove(del);
                                del = nx;
                            }
                            calcOccM.instructions.insertBefore(stop, repl);
                        }
                    }
                }
            }
        }

        // runOcclusion: hoist proxy + guard Max occlusion log
        {
            for (AbstractInsnNode n : occM.instructions.toArray()) {
                if (isMethodCall(n, INVOKESTATIC, SP, "getLevelProxy", "()L" + CLP + ";")) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (isMethodCall(nextReal(nextReal(nextReal(nxt))), INVOKESTATIC, RCU, "rayCast", null)) {
                        occM.instructions.set(n, new VarInsnNode(ALOAD, 2));
                    }
                } else if (n instanceof LdcInsnNode l && "Max occlusion reached after {} steps".equals(l.cst)) {
                    AbstractInsnNode call = l;
                    while (call != null && !isMethodCall(call, INVOKESTATIC, LOGGERS, "logOcclusion", null)) {
                        call = nextReal(call);
                    }
                    require(call != null, "runOcclusion Max occlusion log missing");
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ILOAD, 7));
                    repl.add(new InsnNode(ICONST_1));
                    repl.add(new InsnNode(IADD));
                    repl.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$logMaxOcclusion", "(I)V", false));
                    AbstractInsnNode stop = call.getNext();
                    AbstractInsnNode del = l;
                    while (del != stop) {
                        AbstractInsnNode nx = del.getNext();
                        occM.instructions.remove(del);
                        del = nx;
                    }
                    occM.instructions.insertBefore(stop, repl);
                    break;
                }
            }
        }

        // evaluateEnvironment: (a) dead normalize, (b) Fibonacci cache, (c) 4x Math.exp hoist, (d) clone AABB clamp
        {
            for (AbstractInsnNode n : evalM.instructions.toArray()) {
                if (isMethodCall(n, INVOKEVIRTUAL, VEC3, "normalize", "()L" + VEC3 + ";")) {
                    AbstractInsnNode st18 = nextReal(n);
                    AbstractInsnNode sub = prevReal(n);
                    if (st18 instanceof VarInsnNode vst && vst.getOpcode() == ASTORE && vst.var == 18
                        && isMethodCall(sub, INVOKEVIRTUAL, VEC3, "subtract", "(L" + VEC3 + ";)L" + VEC3 + ";")) {
                        AbstractInsnNode al12 = prevReal(sub);
                        AbstractInsnNode al17 = prevReal(al12);
                        LabelNode lDbg = new LabelNode();
                        LabelNode lAfterDbg = new LabelNode();
                        InsnList gl = new InsnList();
                        gl.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$debugLogging", "()Z", false));
                        gl.add(new JumpInsnNode(IFNE, lDbg));
                        gl.add(new InsnNode(ACONST_NULL));
                        gl.add(new JumpInsnNode(GOTO, lAfterDbg));
                        gl.add(lDbg);
                        gl.add(new FrameNode(F_NEW, 14, new Object[]{
                            INTEGER, DOUBLE, DOUBLE, DOUBLE, "net/minecraft/sounds/SoundSource", ID, FLOAT,
                            "net/minecraft/client/player/LocalPlayer", CL, VEC3, DOUBLE, TOP, FLOAT, VEC3
                        }, 0, new Object[]{}));
                        evalM.instructions.insertBefore(al17, gl);
                        evalM.instructions.insertBefore(st18, lAfterDbg);
                        evalM.instructions.insertBefore(st18, new FrameNode(F_NEW, 14, new Object[]{
                            INTEGER, DOUBLE, DOUBLE, DOUBLE, "net/minecraft/sounds/SoundSource", ID, FLOAT,
                            "net/minecraft/client/player/LocalPlayer", CL, VEC3, DOUBLE, TOP, FLOAT, VEC3
                        }, 1, new Object[]{VEC3}));
                        break;
                    }
                }
            }

            for (AbstractInsnNode n : evalM.instructions.toArray()) {
                if (isMethodCall(n, INVOKESTATIC, "java/lang/Math", "asin", "(D)D")) {
                    AbstractInsnNode start = n;
                    while (start != null) {
                        if (start instanceof VarInsnNode v && v.getOpcode() == ILOAD && v.var == 41) {
                            AbstractInsnNode n1 = nextReal(start);
                            AbstractInsnNode n2 = nextReal(n1);
                            if (n1 != null && n1.getOpcode() == I2F
                                && n2 instanceof VarInsnNode v34 && v34.getOpcode() == ILOAD && v34.var == 34) {
                                break;
                            }
                        }
                        start = prevReal(start);
                    }
                    AbstractInsnNode end = n;
                    while (end != null && !(end instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 45)) {
                        end = nextReal(end);
                    }
                    require(start != null && end != null, "evaluateEnvironment Fibonacci sphere block missing");
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ILOAD, 34));
                    repl.add(new MethodInsnNode(INVOKESTATIC, SP, "oalgo$getSphereDirs", "(I)[L" + VEC3 + ";", false));
                    repl.add(new VarInsnNode(ILOAD, 41));
                    repl.add(new InsnNode(AALOAD));
                    repl.add(new VarInsnNode(ASTORE, 45));
                    AbstractInsnNode stop = end.getNext();
                    AbstractInsnNode del = start;
                    while (del != stop) {
                        AbstractInsnNode nx = del.getNext();
                        evalM.instructions.remove(del);
                        del = nx;
                    }
                    evalM.instructions.insertBefore(stop, repl);
                    // Locals 42, 43, 44 are no longer assigned inside the ray loop; mark them TOP
                    // in every subsequent StackMapTable frame belonging to this loop.
                    for (AbstractInsnNode cur = stop; cur != null; cur = cur.getNext()) {
                        if (cur instanceof VarInsnNode vi && vi.getOpcode() == FSTORE
                            && (vi.var == 42 || vi.var == 43 || vi.var == 44)) {
                            break;
                        }
                        if (cur instanceof FrameNode fn) {
                            if (getFrameSlot(fn, 41) != INTEGER) break;
                            if (getFrameSlot(fn, 42) == FLOAT) padFrameLocal(fn, 42, TOP);
                            if (getFrameSlot(fn, 43) == FLOAT) padFrameLocal(fn, 43, TOP);
                            if (getFrameSlot(fn, 44) == FLOAT) padFrameLocal(fn, 44, TOP);
                        }
                    }
                    break;
                }
            }

            int expIdx = 0;
            for (AbstractInsnNode n : evalM.instructions.toArray()) {
                if (isMethodCall(n, INVOKESTATIC, "java/lang/Math", "exp", "(D)D")) {
                    AbstractInsnNode prev1 = prevReal(n);
                    AbstractInsnNode prev2 = prevReal(prev1);
                    if (prev1 != null && prev1.getOpcode() == DMUL && prev2 != null && prev2.getOpcode() == DCONST_1) {
                        AbstractInsnNode d2f = nextReal(n);
                        AbstractInsnNode dmul = prevReal(prev2);
                        AbstractInsnNode f2d = prevReal(dmul);
                        AbstractInsnNode fl16 = prevReal(f2d);
                        AbstractInsnNode dneg = prevReal(fl16);
                        AbstractInsnNode dl22 = prevReal(dneg);
                        require(d2f != null && d2f.getOpcode() == D2F && dl22 instanceof VarInsnNode v && v.var == 22,
                            "evaluateEnvironment sendGain exp mismatch");
                        if (expIdx == 0) {
                            InsnList store = new InsnList();
                            store.add(new InsnNode(DUP));
                            store.add(new VarInsnNode(FSTORE, 68));
                            evalM.instructions.insert(d2f, store);
                        } else {
                            evalM.instructions.insertBefore(dl22, new VarInsnNode(FLOAD, 68));
                            AbstractInsnNode stop = d2f.getNext();
                            AbstractInsnNode del = dl22;
                            while (del != stop) {
                                AbstractInsnNode nx = del.getNext();
                                evalM.instructions.remove(del);
                                del = nx;
                            }
                        }
                        expIdx++;
                    }
                }
            }
            require(expIdx == 4, "evaluateEnvironment sendGain exp count=" + expIdx);
            clampPrimaryAndBounceRays(evalM);
        }

        addMarker(cn);
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean check = "check".equals(mode);
        int pending = 0;
        int patched = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + rel);
            byte[] res = dispatch(rel, Files.readAllBytes(p), check);
            if (res != null) {
                pending++;
                if (!check) {
                    Path dest = outDir.resolve(rel);
                    Files.createDirectories(dest.getParent());
                    Files.write(dest, res);
                    patched++;
                }
            }
        }
        System.out.println("RESULT pending=" + pending + " patched=" + patched);
        if (check && pending > 0) System.exit(1);
    }
}
"""


def _ogg_duration(raw: bytes) -> float:
    """Return exact duration in seconds from an Ogg Vorbis stream, or 0.0."""
    idx = raw.find(b"\x01vorbis")
    if idx < 0 or idx + 16 > len(raw):
        return 0.0
    _ver, _ch, sr = struct.unpack_from("<IBI", raw, idx + 7)
    if sr <= 0:
        return 0.0
    gpos = -1
    pos = max(0, len(raw) - 65536)
    while True:
        p = raw.find(b"OggS", pos)
        if p < 0 or p + 14 > len(raw):
            break
        g = struct.unpack_from("<q", raw, p + 6)[0]
        if g > 0:
            gpos = g
        pos = p + 4
    return (gpos / sr) if gpos > 0 else 0.0


def _compute_ambient_asset_changes(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes], set[str]]:
    """Return (pending_count, replacements, removals) for lossless AmbientSounds asset fixes."""
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if SOUNDS_JSON not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {SOUNDS_JSON} in {jar_path.name}")
        raw_sj = zf.read(SOUNDS_JSON)
        sj_text = raw_sj.decode("utf-8")
        sj = json.loads(sj_text)

        # 1. Remove beach2.ogg only if unreferenced by sounds.json, all other JSONs, and all .class files.
        if UNREF_OGG in names:
            base = "beach2"
            referenced = base in sj_text
            if not referenced:
                for n in names:
                    if n != SOUNDS_JSON and n.endswith(".json"):
                        if base in zf.read(n).decode("utf-8", errors="replace"):
                            referenced = True
                            break
            if not referenced:
                for n in names:
                    if n.endswith(".class") and b"beach2" in zf.read(n):
                        referenced = True
                        break
            if not referenced:
                pending += 1
                removals.add(UNREF_OGG)

        # 2. Set "stream": true for stream=false sounds whose OGG duration > STREAM_THRESHOLD_SECONDS.
        changed_sj = False
        for _ev, ev_obj in sj.items():
            sounds = ev_obj.get("sounds")
            if not isinstance(sounds, list):
                continue
            for idx, entry in enumerate(sounds):
                if isinstance(entry, str):
                    nm = entry
                    is_stream = False
                elif isinstance(entry, dict):
                    nm = entry.get("name", "")
                    is_stream = bool(entry.get("stream", False))
                else:
                    continue
                if is_stream or not nm:
                    continue
                ns, rel = nm.split(":", 1) if ":" in nm else ("ambientsounds", nm)
                fp = f"assets/{ns}/sounds/{rel}.ogg"
                if fp not in names:
                    continue
                if _ogg_duration(zf.read(fp)) > STREAM_THRESHOLD_SECONDS:
                    if isinstance(entry, str):
                        sounds[idx] = {"name": nm, "stream": True}
                    else:
                        entry["stream"] = True
                    changed_sj = True
        if changed_sj:
            pending += 1
            if not check_only:
                out_txt = json.dumps(sj, indent=4, ensure_ascii=False) + "\n"
                replacements[SOUNDS_JSON] = out_txt.encode("utf-8")
    return pending, replacements, removals


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    tmp_path.unlink(missing_ok=True)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen or fn in removals or is_signature_entry(fn):
                    continue
                seen.add(fn)
                if fn in replacements:
                    data = replacements[fn]
                    dt = FIXED_ZIP_TIME
                    ctype = zipfile.ZIP_DEFLATED if info.compress_type != zipfile.ZIP_STORED else zipfile.ZIP_STORED
                else:
                    data = b"" if info.is_dir() else zin.read(fn)
                    dt = info.date_time
                    ctype = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                out_zi = zipfile.ZipInfo(fn, date_time=dt)
                out_zi.compress_type = ctype
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b"" if fn in replacements else info.extra
                if ctype == zipfile.ZIP_STORED:
                    out_zi.file_size = len(data)
                    out_zi.compress_size = len(data)
                    out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zv:
            nlist = zv.namelist()
            if len(nlist) != len(set(nlist)):
                raise RuntimeError(f"Duplicate entries in {jar_path.name}")
            bad_jij = [zi.filename for zi in zv.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]
            if bad_jij:
                raise RuntimeError(f"Compressed nested JARs in {jar_path.name}: {bad_jij}")
        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _compile_helper(wd: Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchOptAudioSoundPhysics.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    sep = ";" if sys.platform == "win32" else ":"
    return java, f"{wd}{sep}{asm_cp}"


def _classify_jar(jar_path: Path) -> tuple[str, tuple[str, ...]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    has_amb = AMBIENT_CLASSES[0] in names
    has_vc = VOICECHAT_CLASSES[1] in names
    if has_amb and not has_vc:
        return "ambientsounds", AMBIENT_CLASSES
    if has_vc and not has_amb:
        return "voicechat", VOICECHAT_CLASSES
    if has_amb and has_vc:
        return "both", AMBIENT_CLASSES + VOICECHAT_CLASSES
    raise RuntimeError(f"PRECONDITION_MISMATCH: {jar_path.name} is neither AmbientSounds-Suite nor VoiceChat-Suite")


def process_jar(jar_path: Path, java: str, cp: str, check_only: bool, wd: Path) -> int:
    kind, classes = _classify_jar(jar_path)
    sub = Path(tempfile.mkdtemp(dir=wd, prefix=f"{kind}_"))
    in_dir = sub / "in"
    out_dir = sub / "out"
    in_dir.mkdir()
    out_dir.mkdir()

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in classes:
            if rel not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {rel} in {jar_path.name}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))

    mode = "check" if check_only else "apply"
    res = subprocess.run([java, "-cp", cp, "PatchOptAudioSoundPhysics", mode, str(in_dir), str(out_dir), *classes],
                         capture_output=True, text=True)
    if res.returncode not in (0, 1) or "RESULT " not in res.stdout:
        raise RuntimeError(f"PatchOptAudioSoundPhysics failed (rc={res.returncode}):\n{res.stderr}\n{res.stdout}")
    rline = [ln for ln in res.stdout.splitlines() if ln.startswith("RESULT ")][-1]
    kv = dict(tok.split("=") for tok in rline.split()[1:])
    cls_pending = int(kv["pending"])

    asset_pending = 0
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    if kind in ("ambientsounds", "both"):
        asset_pending, asset_repl, asset_rem = _compute_ambient_asset_changes(jar_path, check_only)
        replacements.update(asset_repl)
        removals.update(asset_rem)

    total_pending = cls_pending + asset_pending
    if check_only:
        status = "PATCHED" if total_pending == 0 else "UNPATCHED"
        print(f"CHECK {status}: {jar_path.name} (classes_pending={cls_pending}, assets_pending={asset_pending})")
        return 0 if total_pending == 0 else 1

    for rel in classes:
        p = out_dir / rel
        if p.exists():
            replacements[rel] = p.read_bytes()
    if not replacements and not removals:
        print(f"ALREADY_PATCHED: {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0
    _rewrite_jar(jar_path, replacements, removals)
    print(f"PATCHED: {jar_path.name} (classes={cls_pending}, assets_repl={len(replacements)-cls_pending}, removed={len(removals)}, sha256={sha256_file(jar_path)})")
    return 0


def collect_jars(mods_dir: Path | None, jar_args: list[Path]) -> list[Path]:
    jars: list[Path] = []
    if mods_dir is not None:
        for name in (AMBIENT_JAR_NAME, VOICECHAT_JAR_NAME):
            cand = mods_dir / name
            if cand.is_file():
                jars.append(cand)
    jars.extend(jar_args)
    return jars


def self_test(jars: list[Path], java: str, cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="opt_audio_st_") as td:
        wd = Path(td)
        for src in jars:
            a = wd / f"a_{src.name}"
            b = wd / f"b_{src.name}"
            shutil.copy2(src, a)
            shutil.copy2(src, b)
            rc1 = process_jar(a, java, cp, False, wd)
            h1 = sha256_file(a)
            chk = process_jar(a, java, cp, True, wd)
            rc2 = process_jar(a, java, cp, False, wd)
            h2 = sha256_file(a)
            process_jar(b, java, cp, False, wd)
            hb = sha256_file(b)
            idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
            det = (h1 == hb)
            verify_zip_integrity(a)
            print(f"SELF_TEST {src.name}: IDEM={idem} DET={det} CHECK={chk==0} sha256={h1[:16]}")
            if not (idem and det):
                return 1
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            process_jar(neg, java, cp, True, wd)
        except RuntimeError as exc:
            neg_ok = "PRECONDITION_MISMATCH" in str(exc)
        print(f"SELF_TEST NEG={neg_ok}")
        return 0 if neg_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mods", type=Path, default=None, help="Directory containing AmbientSounds-Suite & VoiceChat-Suite JARs")
    ap.add_argument("--jar", type=Path, action="append", default=[], help="Explicit JAR path(s)")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    jars = collect_jars(args.mods, args.jar)
    if not jars:
        print("ERROR: no target AmbientSounds/VoiceChat JARs found", file=sys.stderr)
        return 2
    for j in jars:
        if not j.is_file():
            print(f"ERROR: JAR not found: {j}", file=sys.stderr)
            return 2

    try:
        with tempfile.TemporaryDirectory(prefix="opt_audio_sp_") as td:
            wd = Path(td)
            java, cp = _compile_helper(wd, args.asm_dir)
            if args.self_test:
                return self_test(jars, java, cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, java, cp, args.check, wd))
            return rc
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
