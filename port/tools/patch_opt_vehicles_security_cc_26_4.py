#!/usr/bin/env python3
"""Slice 10 Optimizer & Bug-Fix Patcher (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Deterministic, idempotent --check / --apply OW2 ASM 9.x + asset-trim patcher covering:
  1. Immersive-Vehicles-26.4-24.0.0.jar
     - mcinterface261/InterfaceRender$BufferSource.endBatch(RenderType): upload non-empty
       MeshData to RenderPearl GpuBuffer and submit via RenderType.prepare().drawFromBuffer()
       onto Minecraft.mainRenderTarget() with LOAD attachments (was silently closing MeshData
       without drawing). Uses a bounded 64-entry deferred-close buffer ring to respect Vulkan
       frame lifetime, guards against null/closed views, and logs any failure once.
     - mcinterface261/BuilderEntityExisting.baseTick(): cache collisionBoxes / interactAttackBoxes
       until entity position, encompassingBox center/size, or 20-tick refresh changes; skip
       beginProfiling/endProfiling when Profiler.get() == InactiveProfiler.INSTANCE.
     - mcinterface261/WrapperWorld: replace per-instance NeoForge.EVENT_BUS.register(this) /
       unregister(this) with a single static dispatcher for LevelTickEvent.{Pre,Post} and
       LevelEvent.Unload (O(D^2) -> O(D)); coalesce mtsdata.dat writes onto a single daemon
       writer thread with CompoundTag.copy() + atomic temp-file move (flushing on unload).
     - mcinterface261/BuilderTileEntityFluidTank.tick(): replace Transaction.openRoot() with
       Transaction.open(Transaction.getCurrentOpenedTransaction()).
  2. CC-Suite-26.4.jar
     - com/buuz135/dysoncubeproject/block/tile/RayReceiverBlockEntity.serverTick():
       guard Titanium BasicTile.syncObject(Float.valueOf(currentPitch)) behind dirty-pitch
       tracking (0 packets when unchanged/night/rain, throttled to <=2 Hz while moving with
       guaranteed final-value sync); guard Energy.BLOCK capability lookup when energy == 0;
       fast-path HashMap.get() before computeIfAbsent().
     - Trim 0-ref root PNG: pack_advancedperipherals.png (47.9 KB comp, verified 0 refs).
  3. Immersive-Suite-26.4.jar
     - net/conczin/immersive_optimization/TickScheduler + TickScheduler$Worker:
       reuse static EMPTY_PRIORITIES when !enableEntities; track & interrupt prior worker
       thread in reset()/setServer() (fixes thread leak on reload); execute tickLevel() on
       the server thread via server.execute() gated by AtomicBoolean (fixes off-thread
       FastUtil EntityTickList.active, ServerLevel.players(), Entity, Frustum & Stats races).
     - Trim 0-ref root PNG: banner.png (432.9 KB comp, verified 0 refs; preserves icon.png,
       man_of_many_planes_icon.png, and all runtime *.bbmodel assets).
  4. SecurityCraft-26.4.jar
     - ClaymoreBlockEntity.tick(): throttle armed entity scan to 5 Hz ((gameTime+hash)&3==0),
       replace stream().findFirst().ifPresent() with direct list check + lambda$tick$1 call.
     - SecurityCameraBlockEntity.tick(): raise periodic sendBlockUpdated from 20 to 200 ticks
       and skip when ChunkMap.getPlayers(ChunkPos.containing(pos), false) is empty.
     - SonicSecuritySystemBlockEntity.tick(): replace stream().allMatch() with indexed loop,
       lazily allocate toRemove, and hoist sync() outside the delink loop.
     - SecureRedstoneInterfaceBlockEntity.{tick,showParticleTrail}: throttle highlight trail
       from 5 to 15 ticks and cap particle density (2.0/block, max 64 steps).
     - SaltData: null-guard static SaltData.instance in all 6 static accessor/mutator methods.
  5. SuperMartijn642-Suite-26.4.jar
     - MagnetItem.inventoryUpdate(): lazy-cache CommonUtils.isModLoaded("itemphysic"),
       throttle to every 2 ticks ((tickCount & 1) == 0), construct AABBs directly without
       4x Vec3.add allocations, and replace 3x List.forEach lambdas with indexed loops.
     (All 19 root PNGs in SuperMartijn642-Suite are referenced by META-INF/neoforge.mods.toml
      and intentionally preserved.)

ASM invariants:
  - ClassReader.EXPAND_FRAMES + ClassWriter(ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES).
  - Explicit FrameNode(Opcodes.F_NEW, ...) matching exact locals/stack on every added branch.
  - Inline CheckClassAdapter + Analyzer<BasicValue>(new BasicVerifier()) + duplicate (name, desc) check.
  - Preserves ZIP_STORED on all nested *.jar entries and strips .SF/.RSA/.DSA/.EC signatures on write.

Usage:
  py -3.14 port/tools/patch_opt_vehicles_security_cc_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_opt_vehicles_security_cc_26_4.py --mods <dir> --apply
  py -3.14 port/tools/patch_opt_vehicles_security_cc_26_4.py --check <jar_or_dir>...
  py -3.14 port/tools/patch_opt_vehicles_security_cc_26_4.py --apply <jar_or_dir>...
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
CC_JAR = "CC-Suite-26.4.jar"
IM_JAR = "Immersive-Suite-26.4.jar"
SC_JAR = "SecurityCraft-26.4.jar"
SM_JAR = "SuperMartijn642-Suite-26.4.jar"

ALL_JARS = (IV_JAR, CC_JAR, IM_JAR, SC_JAR, SM_JAR)

# Verified 0-reference root PNG entries only (checked across mods.toml, JSONs, classes).
TRIM_ENTRIES: dict[str, tuple[str, ...]] = {
    CC_JAR: ("pack_advancedperipherals.png",),
    IM_JAR: ("banner.png",),
}

TARGET_CLASSES: dict[str, tuple[str, ...]] = {
    IV_JAR: (
        "mcinterface261/InterfaceRender$BufferSource.class",
        "mcinterface261/BuilderEntityExisting.class",
        "mcinterface261/WrapperWorld.class",
        "mcinterface261/BuilderTileEntityFluidTank.class",
    ),
    CC_JAR: (
        "com/buuz135/dysoncubeproject/block/tile/RayReceiverBlockEntity.class",
    ),
    IM_JAR: (
        "net/conczin/immersive_optimization/TickScheduler.class",
        "net/conczin/immersive_optimization/TickScheduler$Worker.class",
    ),
    SC_JAR: (
        "net/geforcemods/securitycraft/blockentities/ClaymoreBlockEntity.class",
        "net/geforcemods/securitycraft/blockentities/SecurityCameraBlockEntity.class",
        "net/geforcemods/securitycraft/blockentities/SonicSecuritySystemBlockEntity.class",
        "net/geforcemods/securitycraft/blockentities/SecureRedstoneInterfaceBlockEntity.class",
        "net/geforcemods/securitycraft/misc/SaltData.class",
    ),
    SM_JAR: (
        "com/supermartijn642/simplemagnets/MagnetItem.class",
    ),
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class OptSlice10Patcher implements Opcodes {
    private static final String LMF_DESC =
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
        + "Ljava/lang/invoke/CallSite;";
    private static final Handle LMF_BSM = new Handle(
        H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory", LMF_DESC, false);

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: OptSlice10Patcher <check|apply> <kind> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        boolean apply = "apply".equals(mode);

        int pending = 0;
        int already = 0;
        String[] entries = switch (kind) {
            case "iv" -> new String[] {
                "mcinterface261/InterfaceRender$BufferSource.class",
                "mcinterface261/BuilderEntityExisting.class",
                "mcinterface261/WrapperWorld.class",
                "mcinterface261/BuilderTileEntityFluidTank.class",
            };
            case "cc" -> new String[] {
                "com/buuz135/dysoncubeproject/block/tile/RayReceiverBlockEntity.class",
            };
            case "im" -> new String[] {
                "net/conczin/immersive_optimization/TickScheduler.class",
                "net/conczin/immersive_optimization/TickScheduler$Worker.class",
            };
            case "sc" -> new String[] {
                "net/geforcemods/securitycraft/blockentities/ClaymoreBlockEntity.class",
                "net/geforcemods/securitycraft/blockentities/SecurityCameraBlockEntity.class",
                "net/geforcemods/securitycraft/blockentities/SonicSecuritySystemBlockEntity.class",
                "net/geforcemods/securitycraft/blockentities/SecureRedstoneInterfaceBlockEntity.class",
                "net/geforcemods/securitycraft/misc/SaltData.class",
            };
            case "sm" -> new String[] {
                "com/supermartijn642/simplemagnets/MagnetItem.class",
            };
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };

        for (String entry : entries) {
            Path inFile = inDir.resolve(entry);
            if (!Files.isRegularFile(inFile)) {
                throw new FileNotFoundException("Missing class entry: " + entry);
            }
            byte[] raw = Files.readAllBytes(inFile);
            ClassNode cn = readClass(raw);
            boolean changed = switch (entry) {
                case "mcinterface261/InterfaceRender$BufferSource.class" -> patchIvBufferSource(cn);
                case "mcinterface261/BuilderEntityExisting.class" -> patchIvBuilderEntityExisting(cn);
                case "mcinterface261/WrapperWorld.class" -> patchIvWrapperWorld(cn);
                case "mcinterface261/BuilderTileEntityFluidTank.class" -> patchIvFluidTank(cn);
                case "com/buuz135/dysoncubeproject/block/tile/RayReceiverBlockEntity.class" -> patchCcRayReceiver(cn);
                case "net/conczin/immersive_optimization/TickScheduler.class" -> patchImTickScheduler(cn);
                case "net/conczin/immersive_optimization/TickScheduler$Worker.class" -> patchImTickSchedulerWorker(cn);
                case "net/geforcemods/securitycraft/blockentities/ClaymoreBlockEntity.class" -> patchScClaymore(cn);
                case "net/geforcemods/securitycraft/blockentities/SecurityCameraBlockEntity.class" -> patchScCamera(cn);
                case "net/geforcemods/securitycraft/blockentities/SonicSecuritySystemBlockEntity.class" -> patchScSonic(cn);
                case "net/geforcemods/securitycraft/blockentities/SecureRedstoneInterfaceBlockEntity.class" -> patchScRedstoneInterface(cn);
                case "net/geforcemods/securitycraft/misc/SaltData.class" -> patchScSaltData(cn);
                case "com/supermartijn642/simplemagnets/MagnetItem.class" -> patchSmMagnetItem(cn);
                default -> throw new IllegalStateException(entry);
            };
            if (changed) {
                pending++;
                if (apply) {
                    byte[] out = writeAndVerify(cn);
                    Path outFile = outDir.resolve(entry);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, out);
                    System.out.println("PATCHED: " + entry);
                } else {
                    System.out.println("PENDING: " + entry);
                }
            } else {
                already++;
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }

    // ==================== Shared helpers ====================

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ensureNoDuplicateMembers(cn);
        for (MethodNode mn : cn.methods) {
            AbstractInsnNode prevFrame = null;
            int idx = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
                if (n instanceof FrameNode) {
                    if (prevFrame != null) {
                        throw new IllegalStateException(
                            "Adjacent FrameNodes in " + cn.name + "." + mn.name + mn.desc + " near insn #" + idx);
                    }
                    prevFrame = n;
                } else if (n.getOpcode() >= 0) {
                    prevFrame = null;
                }
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode check = new ClassNode();
        try {
            new ClassReader(out).accept(new CheckClassAdapter(check, true), 0);
        } catch (RuntimeException e) {
            throw new IllegalStateException("CheckClassAdapter failed on " + cn.name + ": " + e.getMessage(), e);
        }
        if (check.version > 69) {
            throw new IllegalStateException("Class major > 69 in " + check.name + ": " + check.version);
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed: " + check.name + "." + mn.name + mn.desc + " -> " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static void ensureNoDuplicateMembers(ClassNode cn) {
        Set<String> fset = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fset.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + cn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> mset = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mset.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + cn.name + "." + m.name + m.desc);
            }
        }
    }

    private static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(F_NEW, locals.length, locals, stack.length, stack);
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return f;
        return null;
    }

    private static void addFieldIfMissing(ClassNode cn, int access, String name, String desc, Object val) {
        if (findField(cn, name) == null) {
            cn.fields.add(new FieldNode(access, name, desc, null, val));
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return m;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == op
            && owner.equals(m.owner)
            && name.equals(m.name)
            && (desc == null || desc.equals(m.desc));
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == op
            && owner.equals(f.owner)
            && name.equals(f.name)
            && (desc == null || desc.equals(f.desc));
    }

    private static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == var;
    }

    private static void clearMethodMeta(MethodNode mn) {
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
    }

    private static InsnNode intConst(int v) {
        return switch (v) {
            case -1 -> new InsnNode(ICONST_M1);
            case 0 -> new InsnNode(ICONST_0);
            case 1 -> new InsnNode(ICONST_1);
            case 2 -> new InsnNode(ICONST_2);
            case 3 -> new InsnNode(ICONST_3);
            case 4 -> new InsnNode(ICONST_4);
            case 5 -> new InsnNode(ICONST_5);
            default -> throw new IllegalArgumentException("" + v);
        };
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    private static void insertBeforeReturns(MethodNode mn, InsnList snippetFactoryReturnCopy) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) rets.add(n);
        }
        for (AbstractInsnNode r : rets) {
            InsnList copy = new InsnList();
            Map<LabelNode, LabelNode> lmap = new IdentityHashMap<>();
            for (AbstractInsnNode x = snippetFactoryReturnCopy.getFirst(); x != null; x = x.getNext()) {
                if (x instanceof LabelNode ln) lmap.put(ln, new LabelNode());
            }
            for (AbstractInsnNode x = snippetFactoryReturnCopy.getFirst(); x != null; x = x.getNext()) {
                copy.add(x.clone(lmap));
            }
            mn.instructions.insertBefore(r, copy);
        }
    }

    // ==================== 1A. IV InterfaceRender$BufferSource.endBatch ====================
    private static boolean patchIvBufferSource(ClassNode cn) {
        final String OWNER = "mcinterface261/InterfaceRender$BufferSource";
        final String RT = "net/minecraft/client/renderer/rendertype/RenderType";
        final String PRT = "net/minecraft/client/renderer/rendertype/PreparedRenderType";
        final String MESH = "com/mojang/blaze3d/vertex/MeshData";
        final String DS = "com/mojang/blaze3d/vertex/MeshData$DrawState";
        final String BB = "com/mojang/blaze3d/vertex/BufferBuilder";
        final String MC = "net/minecraft/client/Minecraft";
        final String GR = "net/minecraft/client/renderer/GameRenderer";
        final String TARGET = "com/mojang/blaze3d/pipeline/RenderTarget";
        final String VIEW = "com/mojang/renderpearl/api/textures/GpuTextureView";
        final String TEX = "com/mojang/renderpearl/api/textures/GpuTexture";
        final String FMT = "com/mojang/renderpearl/api/GpuFormat";
        final String RS = "com/mojang/blaze3d/systems/RenderSystem";
        final String DEV = "com/mojang/renderpearl/api/device/GpuDevice";
        final String ENC = "com/mojang/renderpearl/api/commands/CommandEncoder";
        final String PASS = "com/mojang/renderpearl/api/commands/RenderPass";
        final String RPL = "com/mojang/renderpearl/api/pipeline/RenderPassLayout";
        final String GBUF = "com/mojang/renderpearl/api/buffers/GpuBuffer";
        final String TOPO = "com/mojang/renderpearl/api/pipeline/PrimitiveTopology";
        final String IDXT = "com/mojang/renderpearl/api/pipeline/IndexType";
        final String AUTO = "com/mojang/blaze3d/systems/RenderSystem$AutoStorageIndexBuffer";
        final String EXEC = "net/minecraft/client/renderer/StagedVertexBuffer$ExecuteInfo";
        final String DEQUE = "java/util/ArrayDeque";
        final String SUP = "java/util/function/Supplier";
        final String OPT = "java/util/Optional";
        final String OPTD = "java/util/OptionalDouble";
        final String THROW = "java/lang/Throwable";
        final String BYTEBUF = "java/nio/ByteBuffer";

        if (findField(cn, "oalgo$deferredBuffers") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$deferredBuffers", "L" + DEQUE + ";", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$drawErrorLogged", "Z", null);

        MethodNode clinit = ensureClinit(cn);
        InsnList clInit = new InsnList();
        clInit.add(new TypeInsnNode(NEW, DEQUE));
        clInit.add(new InsnNode(DUP));
        clInit.add(new MethodInsnNode(INVOKESPECIAL, DEQUE, "<init>", "()V", false));
        clInit.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$deferredBuffers", "L" + DEQUE + ";"));
        clinit.instructions.insert(clInit);

        // Supplier lambdas for RenderPearl debug labels
        MethodNode vbName = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$vbName", "()Ljava/lang/String;", null, null);
        vbName.instructions.add(new LdcInsnNode("mts_vb"));
        vbName.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(vbName);

        MethodNode ibName = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$ibName", "()Ljava/lang/String;", null, null);
        ibName.instructions.add(new LdcInsnNode("mts_ib"));
        ibName.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(ibName);

        MethodNode rpName = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$rpName", "()Ljava/lang/String;", null, null);
        rpName.instructions.add(new LdcInsnNode("mts_batch"));
        rpName.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(rpName);

        // Helper: track & retire transient GPU buffers (ring cap 64 to respect Vulkan frame lifetime)
        MethodNode defer = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$deferClose", "(L" + GBUF + ";)V", null, null);
        InsnList dl = defer.instructions;
        LabelNode dLoop = new LabelNode();
        LabelNode dDone = new LabelNode();
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new JumpInsnNode(IFNULL, dDone));
        dl.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$deferredBuffers", "L" + DEQUE + ";"));
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new MethodInsnNode(INVOKEVIRTUAL, DEQUE, "addLast", "(Ljava/lang/Object;)V", false));
        dl.add(dLoop);
        dl.add(fNew(new Object[] {GBUF}, new Object[] {}));
        dl.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$deferredBuffers", "L" + DEQUE + ";"));
        dl.add(new MethodInsnNode(INVOKEVIRTUAL, DEQUE, "size", "()I", false));
        dl.add(new IntInsnNode(BIPUSH, 64));
        dl.add(new JumpInsnNode(IF_ICMPLE, dDone));
        dl.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$deferredBuffers", "L" + DEQUE + ";"));
        dl.add(new MethodInsnNode(INVOKEVIRTUAL, DEQUE, "pollFirst", "()Ljava/lang/Object;", false));
        dl.add(new TypeInsnNode(CHECKCAST, GBUF));
        dl.add(new MethodInsnNode(INVOKEINTERFACE, GBUF, "close", "()V", true));
        dl.add(new JumpInsnNode(GOTO, dLoop));
        dl.add(dDone);
        dl.add(fNew(new Object[] {GBUF}, new Object[] {}));
        dl.add(new InsnNode(RETURN));
        cn.methods.add(defer);

        // Helper: drain deferred GPU buffer ring safely
        MethodNode drainFn = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$drainDeferred", "()V", null, null);
        InsnList drain = drainFn.instructions;
        LabelNode cLoop = new LabelNode();
        LabelNode cDone = new LabelNode();
        drain.add(cLoop);
        drain.add(fNew(new Object[] {}, new Object[] {}));
        drain.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$deferredBuffers", "L" + DEQUE + ";"));
        drain.add(new MethodInsnNode(INVOKEVIRTUAL, DEQUE, "pollFirst", "()Ljava/lang/Object;", false));
        drain.add(new TypeInsnNode(CHECKCAST, GBUF));
        drain.add(new InsnNode(DUP));
        drain.add(new JumpInsnNode(IFNULL, cDone));
        drain.add(new MethodInsnNode(INVOKEINTERFACE, GBUF, "close", "()V", true));
        drain.add(new JumpInsnNode(GOTO, cLoop));
        drain.add(cDone);
        drain.add(fNew(new Object[] {}, new Object[] {GBUF}));
        drain.add(new InsnNode(POP));
        drain.add(new InsnNode(RETURN));
        cn.methods.add(drainFn);

        // Drain deferred ring on oalgo$closeAll() right after this.endBatch() flushes active builders
        MethodNode closeAll = findMethod(cn, "oalgo$closeAll", "()V");
        if (closeAll != null) {
            AbstractInsnNode endBatchZero = null;
            for (AbstractInsnNode n = closeAll.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isMethod(n, INVOKEVIRTUAL, OWNER, "endBatch", "()V")) {
                    endBatchZero = n;
                    break;
                }
            }
            MethodInsnNode callDrain = new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$drainDeferred", "()V", false);
            if (endBatchZero != null) {
                closeAll.instructions.insert(endBatchZero, callDrain);
            } else {
                closeAll.instructions.insert(callDrain);
            }
            clearMethodMeta(closeAll);
        }

        // Helper: oalgo$drawMesh(RenderType, MeshData)V
        MethodNode dm = new MethodNode(
            ACC_PRIVATE | ACC_STATIC, "oalgo$drawMesh", "(L" + RT + ";L" + MESH + ";)V", null, null);
        InsnList il = dm.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        LabelNode hasDepth = new LabelNode();
        LabelNode afterLayout = new LabelNode();
        LabelNode customIdx = new LabelNode();
        LabelNode afterIdx = new LabelNode();
        LabelNode passOpen = new LabelNode();
        LabelNode passNoDepth = new LabelNode();
        LabelNode passTryStart = new LabelNode();
        LabelNode passTryEnd = new LabelNode();
        LabelNode passCatch = new LabelNode();
        LabelNode passFinally = new LabelNode();
        LabelNode cleanRet = new LabelNode();
        LabelNode retNow = new LabelNode();
        LabelNode alreadyLogged = new LabelNode();

        // Locals:
        // 0: RT, 1: MESH, 2: DS, 3: DEV, 4: MC, 5: TARGET, 6: VIEW(color), 7: VIEW(depth),
        // 8: BYTEBUF(vb), 9: GBUF(vGpu), 10: BYTEBUF(ib), 11: GBUF(customIdxGpu),
        // 12: IDXT, 13: RPL, 14: PRT, 15: ENC, 16: PASS, 17: THROW
        Handle hVb = new Handle(H_INVOKESTATIC, OWNER, "oalgo$vbName", "()Ljava/lang/String;", false);
        Handle hIb = new Handle(H_INVOKESTATIC, OWNER, "oalgo$ibName", "()Ljava/lang/String;", false);
        Handle hRp = new Handle(H_INVOKESTATIC, OWNER, "oalgo$rpName", "()Ljava/lang/String;", false);
        Type supSam = Type.getMethodType("()Ljava/lang/String;");

        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MESH, "drawState", "()L" + DS + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "vertexCount", "()I", false));
        il.add(new JumpInsnNode(IFLE, cleanRet));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "indexCount", "()I", false));
        il.add(new JumpInsnNode(IFLE, cleanRet));

        il.add(new MethodInsnNode(INVOKESTATIC, RS, "tryGetDevice", "()L" + DEV + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, cleanRet));

        il.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, cleanRet));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, MC, "gameRenderer", "L" + GR + ";"));
        il.add(new JumpInsnNode(IFNULL, cleanRet));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(GETFIELD, MC, "gameRenderer", "L" + GR + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, GR, "mainRenderTarget", "()L" + TARGET + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, cleanRet));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TARGET, "getColorTextureView", "()L" + VIEW + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, cleanRet));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, VIEW, "isClosed", "()Z", true));
        il.add(new JumpInsnNode(IFNE, cleanRet));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TARGET, "getDepthTextureView", "()L" + VIEW + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, passNoDepth));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, VIEW, "isClosed", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, hasDepth));
        il.add(passNoDepth);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW}, new Object[] {}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(hasDepth);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW}, new Object[] {}));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MESH, "vertexBuffer", "()L" + BYTEBUF + ";", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, cleanRet));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTEBUF, "hasRemaining", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, cleanRet));

        // Create GPU vertex buffer (USAGE_VERTEX | USAGE_COPY_DST = 32 | 8 = 40 -> use GETSTATIC!)
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InvokeDynamicInsnNode("get", "()L" + SUP + ";", LMF_BSM, Type.getMethodType("()Ljava/lang/Object;"), hVb, supSam));
        il.add(new FieldInsnNode(GETSTATIC, GBUF, "USAGE_VERTEX", "I"));
        il.add(new FieldInsnNode(GETSTATIC, GBUF, "USAGE_COPY_DST", "I"));
        il.add(new InsnNode(IOR));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DEV, "createBuffer", "(L" + SUP + ";IL" + BYTEBUF + ";)L" + GBUF + ";", true));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$deferClose", "(L" + GBUF + ";)V", false));

        // Index buffer
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MESH, "indexBuffer", "()L" + BYTEBUF + ";", false));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new JumpInsnNode(IFNULL, customIdx));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BYTEBUF, "hasRemaining", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, customIdx));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InvokeDynamicInsnNode("get", "()L" + SUP + ";", LMF_BSM, Type.getMethodType("()Ljava/lang/Object;"), hIb, supSam));
        il.add(new FieldInsnNode(GETSTATIC, GBUF, "USAGE_INDEX", "I"));
        il.add(new FieldInsnNode(GETSTATIC, GBUF, "USAGE_COPY_DST", "I"));
        il.add(new InsnNode(IOR));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DEV, "createBuffer", "(L" + SUP + ";IL" + BYTEBUF + ";)L" + GBUF + ";", true));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$deferClose", "(L" + GBUF + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "indexType", "()L" + IDXT + ";", false));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new JumpInsnNode(GOTO, afterIdx));

        il.add(customIdx);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF}, new Object[] {}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "primitiveTopology", "()L" + TOPO + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, RS, "getSequentialBuffer", "(L" + TOPO + ";)L" + AUTO + ";", false));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "indexCount", "()I", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AUTO, "getBuffer", "(I)L" + GBUF + ";", false));
        il.add(new InsnNode(POP));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AUTO, "type", "()L" + IDXT + ";", false));
        il.add(new VarInsnNode(ASTORE, 12));

        il.add(afterIdx);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF, GBUF, IDXT}, new Object[] {}));

        // RenderPassLayout.simple("mts_batch", colorFmt, 1, depthFmt) or simple("mts_batch", colorFmt, 1)
        il.add(new VarInsnNode(ALOAD, 7));
        LabelNode noDepthLayout = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, noDepthLayout));
        il.add(new LdcInsnNode("mts_batch"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, VIEW, "texture", "()L" + TEX + ";", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, TEX, "getFormat", "()L" + FMT + ";", true));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, VIEW, "texture", "()L" + TEX + ";", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, TEX, "getFormat", "()L" + FMT + ";", true));
        il.add(new MethodInsnNode(INVOKESTATIC, RPL, "simple", "(Ljava/lang/String;L" + FMT + ";IL" + FMT + ";)L" + RPL + ";", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new JumpInsnNode(GOTO, afterLayout));

        il.add(noDepthLayout);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF, GBUF, IDXT}, new Object[] {}));
        il.add(new LdcInsnNode("mts_batch"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, VIEW, "texture", "()L" + TEX + ";", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, TEX, "getFormat", "()L" + FMT + ";", true));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKESTATIC, RPL, "simple", "(Ljava/lang/String;L" + FMT + ";I)L" + RPL + ";", false));
        il.add(new VarInsnNode(ASTORE, 13));

        il.add(afterLayout);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF, GBUF, IDXT, RPL}, new Object[] {}));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RT, "prepare", "()L" + PRT + ";", false));
        il.add(new VarInsnNode(ASTORE, 14));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DEV, "createCommandEncoder", "()L" + ENC + ";", true));
        il.add(new VarInsnNode(ASTORE, 15));

        il.add(new VarInsnNode(ALOAD, 7));
        LabelNode openNoDepth = new LabelNode();
        il.add(new JumpInsnNode(IFNULL, openNoDepth));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new InvokeDynamicInsnNode("get", "()L" + SUP + ";", LMF_BSM, Type.getMethodType("()Ljava/lang/Object;"), hRp, supSam));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, OPTD, "empty", "()L" + OPTD + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ENC, "createRenderPass", "(L" + SUP + ";L" + RPL + ";L" + VIEW + ";L" + OPT + ";L" + VIEW + ";L" + OPTD + ";)L" + PASS + ";", true));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(new JumpInsnNode(GOTO, passOpen));

        il.add(openNoDepth);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF, GBUF, IDXT, RPL, PRT, ENC}, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new InvokeDynamicInsnNode("get", "()L" + SUP + ";", LMF_BSM, Type.getMethodType("()Ljava/lang/Object;"), hRp, supSam));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ENC, "createRenderPass", "(L" + SUP + ";L" + RPL + ";L" + VIEW + ";L" + OPT + ";)L" + PASS + ";", true));
        il.add(new VarInsnNode(ASTORE, 16));

        il.add(passOpen);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF, GBUF, IDXT, RPL, PRT, ENC, PASS}, new Object[] {}));
        il.add(passTryStart);
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new TypeInsnNode(NEW, EXEC));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "indexCount", "()I", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, DS, "primitiveTopology", "()L" + TOPO + ";", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, EXEC, "<init>", "(L" + GBUF + ";L" + GBUF + ";L" + IDXT + ";IIIL" + TOPO + ";)V", false));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PRT, "drawFromBuffer", "(L" + EXEC + ";L" + PASS + ";)V", false));
        il.add(passTryEnd);
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PASS, "close", "()V", true));
        il.add(new JumpInsnNode(GOTO, cleanRet));

        il.add(passCatch);
        il.add(fNew(new Object[] {RT, MESH, DS, DEV, MC, TARGET, VIEW, VIEW, BYTEBUF, GBUF, BYTEBUF, GBUF, IDXT, RPL, PRT, ENC, PASS}, new Object[] {THROW}));
        il.add(new VarInsnNode(ASTORE, 17));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new MethodInsnNode(INVOKEINTERFACE, PASS, "close", "()V", true));
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(ATHROW));

        il.add(cleanRet);
        il.add(fNew(new Object[] {RT, MESH}, new Object[] {}));
        il.add(tryEnd);
        il.add(new JumpInsnNode(GOTO, retNow));

        il.add(catchAll);
        il.add(fNew(new Object[] {RT, MESH}, new Object[] {THROW}));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$drawErrorLogged", "Z"));
        il.add(new JumpInsnNode(IFNE, retNow));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$drawErrorLogged", "Z"));
        il.add(new FieldInsnNode(GETSTATIC, "minecrafttransportsimulator/mcinterface/InterfaceManager", "coreInterface", "Lminecrafttransportsimulator/mcinterface/IInterfaceCore;"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, THROW, "toString", "()Ljava/lang/String;", false));
        il.add(new InvokeDynamicInsnNode("makeConcatWithConstants", "(Ljava/lang/String;)Ljava/lang/String;",
            new Handle(H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;", false),
            "MTS RenderPearl endBatch failed (logged once): \u0001"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "minecrafttransportsimulator/mcinterface/IInterfaceCore", "logError", "(Ljava/lang/String;)V", true));

        il.add(retNow);
        il.add(fNew(new Object[] {RT, MESH}, new Object[] {}));
        il.add(new InsnNode(RETURN));

        dm.tryCatchBlocks.add(new TryCatchBlockNode(passTryStart, passTryEnd, passCatch, null));
        dm.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, THROW));
        cn.methods.add(dm);

        // Wire endBatch(RenderType): before mesh.close(), invoke oalgo$drawMesh(renderType, mesh)
        MethodNode endBatch = requireMethod(cn, "endBatch", "(L" + RT + ";)V");
        AbstractInsnNode closeCall = null;
        for (AbstractInsnNode n = endBatch.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, MESH, "close", "()V")) {
                closeCall = n;
                break;
            }
        }
        if (closeCall == null) throw new IllegalStateException("MeshData.close() not found in endBatch");
        InsnList hook = new InsnList();
        LabelNode hTry = new LabelNode();
        LabelNode hEnd = new LabelNode();
        LabelNode hCatch = new LabelNode();
        // Reuse existing LabelNode after mesh.close() (target of ifnull checks) to avoid duplicate FrameNodes.
        LabelNode existingRet = null;
        for (AbstractInsnNode scan = closeCall.getNext(); scan != null && scan.getOpcode() < 0; scan = scan.getNext()) {
            if (scan instanceof LabelNode ln) {
                existingRet = ln;
                break;
            }
        }
        LabelNode hDone = existingRet != null ? existingRet : new LabelNode();
        // Stack has [mesh] right before mesh.close(); replace [aload 3, invokevirtual close] with try/finally!
        AbstractInsnNode prevLoad = prevReal(closeCall.getPrevious());
        if (!isVar(prevLoad, ALOAD, 3)) {
            throw new IllegalStateException("Unexpected instruction before MeshData.close() in endBatch");
        }
        hook.add(hTry);
        hook.add(new VarInsnNode(ALOAD, 1));
        hook.add(new VarInsnNode(ALOAD, 3));
        hook.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$drawMesh", "(L" + RT + ";L" + MESH + ";)V", false));
        hook.add(hEnd);
        hook.add(new VarInsnNode(ALOAD, 3));
        hook.add(new MethodInsnNode(INVOKEVIRTUAL, MESH, "close", "()V", false));
        hook.add(new JumpInsnNode(GOTO, hDone));
        hook.add(hCatch);
        hook.add(fNew(new Object[] {OWNER, RT, BB, MESH}, new Object[] {THROW}));
        hook.add(new VarInsnNode(ASTORE, 4));
        hook.add(new VarInsnNode(ALOAD, 3));
        hook.add(new MethodInsnNode(INVOKEVIRTUAL, MESH, "close", "()V", false));
        hook.add(new VarInsnNode(ALOAD, 4));
        hook.add(new InsnNode(ATHROW));
        if (existingRet == null) {
            hook.add(hDone);
            hook.add(fNew(new Object[] {OWNER, RT, BB, MESH}, new Object[] {}));
        }
        endBatch.instructions.insertBefore(prevLoad, hook);
        endBatch.instructions.remove(prevLoad);
        endBatch.instructions.remove(closeCall);
        endBatch.tryCatchBlocks.add(new TryCatchBlockNode(hTry, hEnd, hCatch, null));
        clearMethodMeta(endBatch);
        return true;
    }

    // ==================== 1B. IV BuilderEntityExisting.baseTick ====================
    private static boolean patchIvBuilderEntityExisting(ClassNode cn) {
        final String OWNER = "mcinterface261/BuilderEntityExisting";
        final String INTERACT = "minecrafttransportsimulator/entities/components/AEntityE_Interactable";
        final String BBOX = "minecrafttransportsimulator/baseclasses/BoundingBox";
        final String P3D = "minecrafttransportsimulator/baseclasses/Point3D";
        final String WCOL = "mcinterface261/WrapperAABBCollective";
        final String AABB = "net/minecraft/world/phys/AABB";
        final String WORLD = "minecrafttransportsimulator/mcinterface/AWrapperWorld";
        final String PROFILER = "net/minecraft/util/profiling/Profiler";
        final String INACTIVE = "net/minecraft/util/profiling/InactiveProfiler";

        if (findField(cn, "oalgo$hasColCache") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$hasColCache", "Z", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastGx", "D", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastGy", "D", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastGz", "D", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastWr", "D", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastHr", "D", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastDr", "D", null);

        // Add private boolean oalgo$refreshCollisionBoxes(AEntityE_Interactable)
        MethodNode ref = new MethodNode(
            ACC_PRIVATE, "oalgo$refreshCollisionBoxes", "(L" + INTERACT + ";)Z", null, null);
        InsnList rl = ref.instructions;
        LabelNode doRefresh = new LabelNode();
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new FieldInsnNode(GETFIELD, INTERACT, "encompassingBox", "L" + BBOX + ";"));
        rl.add(new VarInsnNode(ASTORE, 2));
        rl.add(new VarInsnNode(ALOAD, 2));
        rl.add(new FieldInsnNode(GETFIELD, BBOX, "globalCenter", "L" + P3D + ";"));
        rl.add(new VarInsnNode(ASTORE, 3));

        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$hasColCache", "Z"));
        rl.add(new JumpInsnNode(IFEQ, doRefresh));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, OWNER, "collisionBoxes", "L" + WCOL + ";"));
        rl.add(new JumpInsnNode(IFNULL, doRefresh));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, OWNER, "interactAttackBoxes", "L" + WCOL + ";"));
        rl.add(new JumpInsnNode(IFNULL, doRefresh));
        // Periodic refresh every 20 ticks to pick up rotated/modified parts
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new FieldInsnNode(GETFIELD, INTERACT, "ticksExisted", "J"));
        rl.add(new LdcInsnNode(20L));
        rl.add(new InsnNode(LREM));
        rl.add(new InsnNode(LCONST_0));
        rl.add(new InsnNode(LCMP));
        rl.add(new JumpInsnNode(IFEQ, doRefresh));

        String[][] checks = {
            {P3D, "x", "oalgo$lastGx", "3"},
            {P3D, "y", "oalgo$lastGy", "3"},
            {P3D, "z", "oalgo$lastGz", "3"},
            {BBOX, "widthRadius", "oalgo$lastWr", "2"},
            {BBOX, "heightRadius", "oalgo$lastHr", "2"},
            {BBOX, "depthRadius", "oalgo$lastDr", "2"},
        };
        for (String[] c : checks) {
            rl.add(new VarInsnNode(ALOAD, Integer.parseInt(c[3])));
            rl.add(new FieldInsnNode(GETFIELD, c[0], c[1], "D"));
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new FieldInsnNode(GETFIELD, OWNER, c[2], "D"));
            rl.add(new InsnNode(DCMPL));
            rl.add(new JumpInsnNode(IFNE, doRefresh));
        }
        rl.add(new InsnNode(ICONST_0));
        rl.add(new InsnNode(IRETURN));

        rl.add(doRefresh);
        rl.add(fNew(new Object[] {OWNER, INTERACT, BBOX, P3D}, new Object[] {}));
        for (String[] c : checks) {
            rl.add(new VarInsnNode(ALOAD, 0));
            rl.add(new VarInsnNode(ALOAD, Integer.parseInt(c[3])));
            rl.add(new FieldInsnNode(GETFIELD, c[0], c[1], "D"));
            rl.add(new FieldInsnNode(PUTFIELD, OWNER, c[2], "D"));
        }
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new InsnNode(ICONST_1));
        rl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$hasColCache", "Z"));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new TypeInsnNode(NEW, WCOL));
        rl.add(new InsnNode(DUP));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new InsnNode(ICONST_1));
        rl.add(new MethodInsnNode(INVOKESPECIAL, WCOL, "<init>", "(L" + INTERACT + ";Z)V", false));
        rl.add(new FieldInsnNode(PUTFIELD, OWNER, "collisionBoxes", "L" + WCOL + ";"));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new FieldInsnNode(GETFIELD, OWNER, "collisionBoxes", "L" + WCOL + ";"));
        rl.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "setBoundingBox", "(L" + AABB + ";)V", false));
        rl.add(new VarInsnNode(ALOAD, 0));
        rl.add(new TypeInsnNode(NEW, WCOL));
        rl.add(new InsnNode(DUP));
        rl.add(new VarInsnNode(ALOAD, 1));
        rl.add(new InsnNode(ICONST_0));
        rl.add(new MethodInsnNode(INVOKESPECIAL, WCOL, "<init>", "(L" + INTERACT + ";Z)V", false));
        rl.add(new FieldInsnNode(PUTFIELD, OWNER, "interactAttackBoxes", "L" + WCOL + ";"));
        rl.add(new InsnNode(ICONST_1));
        rl.add(new InsnNode(IRETURN));
        cn.methods.add(ref);

        // Replace beginProfiling .. endProfiling wrapper around WrapperAABBCollective allocations in baseTick()
        MethodNode bt = requireMethod(cn, "baseTick", "()V");
        AbstractInsnNode beginCall = null;
        AbstractInsnNode afterSecondPut = null;
        for (AbstractInsnNode n = bt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, WORLD, "beginProfiling", "(Ljava/lang/String;Z)V")) {
                beginCall = n;
            }
            if (beginCall != null && afterSecondPut == null
                && isField(n, PUTFIELD, OWNER, "interactAttackBoxes", "L" + WCOL + ";")) {
                afterSecondPut = n;
                break;
            }
        }
        if (beginCall == null || afterSecondPut == null) {
            throw new IllegalStateException("CollisionOverhead block not found in BuilderEntityExisting.baseTick");
        }
        // Find start of `this.entity.world.beginProfiling(...)` (aload 0)
        AbstractInsnNode startNode = beginCall;
        for (int i = 0; i < 6; i++) {
            startNode = prevReal(startNode.getPrevious());
            if (isVar(startNode, ALOAD, 0)) break;
        }
        // Remove unconditional beginProfiling..interactAttackBoxes putfield and replace with cached helper
        AbstractInsnNode cur = startNode;
        AbstractInsnNode stop = afterSecondPut.getNext();
        while (cur != stop) {
            AbstractInsnNode nxt = cur.getNext();
            bt.instructions.remove(cur);
            cur = nxt;
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new VarInsnNode(ALOAD, 1));
        rep.add(new MethodInsnNode(INVOKESPECIAL, OWNER, "oalgo$refreshCollisionBoxes", "(L" + INTERACT + ";)Z", false));
        rep.add(new InsnNode(POP));
        bt.instructions.insertBefore(stop, rep);

        // Also remove the matching endProfiling() call right after the dimension refresh block
        for (AbstractInsnNode n = bt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, WORLD, "endProfiling", "()V")) {
                AbstractInsnNode a0 = prevReal(n.getPrevious());
                AbstractInsnNode gf = a0 != null ? prevReal(a0.getPrevious()) : null;
                AbstractInsnNode ld = gf != null ? prevReal(gf.getPrevious()) : null;
                if (isVar(ld, ALOAD, 0)) {
                    // Retarget jumps pointing at endProfiling (bc 305) to the following label (bc 315)
                    // and drop the orphaned FrameNode so two frames never collapse onto the same offset.
                    LabelNode afterEndLabel = null;
                    for (AbstractInsnNode s = n.getNext(); s != null && s.getOpcode() < 0; s = s.getNext()) {
                        if (s instanceof LabelNode ln) {
                            afterEndLabel = ln;
                            break;
                        }
                    }
                    if (afterEndLabel != null) {
                        Set<LabelNode> oldLabels = Collections.newSetFromMap(new IdentityHashMap<>());
                        List<FrameNode> oldFrames = new ArrayList<>();
                        for (AbstractInsnNode s = ld.getPrevious(); s != null && s.getOpcode() < 0; s = s.getPrevious()) {
                            if (s instanceof LabelNode ln) oldLabels.add(ln);
                            if (s instanceof FrameNode fn) oldFrames.add(fn);
                        }
                        if (!oldLabels.isEmpty()) {
                            for (AbstractInsnNode s = bt.instructions.getFirst(); s != null; s = s.getNext()) {
                                if (s instanceof JumpInsnNode j && oldLabels.contains(j.label)) {
                                    j.label = afterEndLabel;
                                }
                            }
                        }
                        for (FrameNode fn : oldFrames) {
                            bt.instructions.remove(fn);
                        }
                    }
                    bt.instructions.remove(ld);
                    bt.instructions.remove(gf);
                    bt.instructions.remove(a0);
                    bt.instructions.remove(n);
                    break;
                }
            }
        }
        clearMethodMeta(bt);
        return true;
    }

    // ==================== 1C. IV WrapperWorld ====================
    private static boolean patchIvWrapperWorld(ClassNode cn) {
        final String OWNER = "mcinterface261/WrapperWorld";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String WNBT = "mcinterface261/WrapperNBT";
        final String IWNBT = "minecrafttransportsimulator/mcinterface/IWrapperNBT";
        final String TAG = "net/minecraft/nbt/CompoundTag";
        final String NBTIO = "net/minecraft/nbt/NbtIo";
        final String PATH = "java/nio/file/Path";
        final String FILES = "java/nio/file/Files";
        final String STD_COPY = "java/nio/file/StandardCopyOption";
        final String COPY_OPT = "java/nio/file/CopyOption";
        final String EXEC_SVC = "java/util/concurrent/ExecutorService";
        final String EXECUTORS = "java/util/concurrent/Executors";
        final String THREAD = "java/lang/Thread";
        final String RUNNABLE = "java/lang/Runnable";
        final String ATOMIC_BOOL = "java/util/concurrent/atomic/AtomicBoolean";
        final String BUS = "net/neoforged/bus/api/IEventBus";
        final String NEO = "net/neoforged/neoforge/common/NeoForge";
        final String PRE = "net/neoforged/neoforge/event/tick/LevelTickEvent$Pre";
        final String POST = "net/neoforged/neoforge/event/tick/LevelTickEvent$Post";
        final String UNLOAD = "net/neoforged/neoforge/event/level/LevelEvent$Unload";
        final String PKT_UPD = "minecrafttransportsimulator/packets/instances/PacketWorldSavedDataUpdate";
        final String PKT_IF = "minecrafttransportsimulator/mcinterface/IInterfacePacket";
        final String IF_MGR = "minecrafttransportsimulator/mcinterface/InterfaceManager";
        final String PKT_BASE = "minecrafttransportsimulator/packets/components/APacketBase";
        final String CONS = "java/util/function/Consumer";
        final String THROW = "java/lang/Throwable";
        final String MAP = "java/util/Map";
        final String FILE = "java/io/File";
        final String OBJECT = "java/lang/Object";

        if (findField(cn, "oalgo$busRegistered") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$busRegistered", "Z", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$saveExecutor", "L" + EXEC_SVC + ";", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$saveQueued", "L" + ATOMIC_BOOL + ";", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_VOLATILE, "oalgo$pendingTag", "L" + TAG + ";", null);

        // Daemon thread factory method
        MethodNode tf = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$newSaveThread", "(L" + RUNNABLE + ";)L" + THREAD + ";", null, null);
        tf.instructions.add(new TypeInsnNode(NEW, THREAD));
        tf.instructions.add(new InsnNode(DUP));
        tf.instructions.add(new VarInsnNode(ALOAD, 0));
        tf.instructions.add(new LdcInsnNode("MTS-SavedData-IO"));
        tf.instructions.add(new MethodInsnNode(INVOKESPECIAL, THREAD, "<init>", "(L" + RUNNABLE + ";Ljava/lang/String;)V", false));
        tf.instructions.add(new InsnNode(DUP));
        tf.instructions.add(new InsnNode(ICONST_1));
        tf.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "setDaemon", "(Z)V", false));
        tf.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(tf);

        // <clinit>: init oalgo$saveExecutor
        MethodNode clinit = ensureClinit(cn);
        Handle hTf = new Handle(H_INVOKESTATIC, OWNER, "oalgo$newSaveThread", "(L" + RUNNABLE + ";)L" + THREAD + ";", false);
        InsnList clInit = new InsnList();
        clInit.add(new InvokeDynamicInsnNode(
            "newThread",
            "()Ljava/util/concurrent/ThreadFactory;",
            LMF_BSM,
            Type.getMethodType("(Ljava/lang/Runnable;)Ljava/lang/Thread;"),
            hTf,
            Type.getMethodType("(Ljava/lang/Runnable;)Ljava/lang/Thread;")));
        clInit.add(new MethodInsnNode(INVOKESTATIC, EXECUTORS, "newSingleThreadExecutor", "(Ljava/util/concurrent/ThreadFactory;)L" + EXEC_SVC + ";", false));
        clInit.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$saveExecutor", "L" + EXEC_SVC + ";"));
        insertBeforeReturns(clinit, clInit);

        // Static event dispatchers -> O(D) instead of O(D^2)
        String[][] dispatches = {
            {"oalgo$dispatchTickPre", PRE, "onIVWorldTickPre", "getLevel", "()L" + LEVEL + ";"},
            {"oalgo$dispatchTickPost", POST, "onIVWorldTickPost", "getLevel", "()L" + LEVEL + ";"},
            {"oalgo$dispatchUnload", UNLOAD, "onIVWorldUnload", "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;"},
        };
        for (String[] d : dispatches) {
            MethodNode dm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, d[0], "(L" + d[1] + ";)V", null, null);
            LabelNode end = new LabelNode();
            dm.instructions.add(new FieldInsnNode(GETSTATIC, OWNER, "worldWrappers", "L" + MAP + ";"));
            dm.instructions.add(new VarInsnNode(ALOAD, 0));
            dm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, d[1], d[3], d[4], false));
            dm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(L" + OBJECT + ";)L" + OBJECT + ";", true));
            dm.instructions.add(new TypeInsnNode(CHECKCAST, OWNER));
            dm.instructions.add(new VarInsnNode(ASTORE, 1));
            dm.instructions.add(new VarInsnNode(ALOAD, 1));
            dm.instructions.add(new JumpInsnNode(IFNULL, end));
            dm.instructions.add(new VarInsnNode(ALOAD, 1));
            dm.instructions.add(new VarInsnNode(ALOAD, 0));
            dm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, d[2], "(L" + d[1] + ";)V", false));
            dm.instructions.add(end);
            dm.instructions.add(fNew(new Object[] {d[1], OWNER}, new Object[] {}));
            dm.instructions.add(new InsnNode(RETURN));
            cn.methods.add(dm);
        }

        // oalgo$registerBusOnce()
        MethodNode reg = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED, "oalgo$registerBusOnce", "()V", null, null);
        LabelNode regDone = new LabelNode();
        reg.instructions.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$busRegistered", "Z"));
        reg.instructions.add(new JumpInsnNode(IFNE, regDone));
        reg.instructions.add(new InsnNode(ICONST_1));
        reg.instructions.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$busRegistered", "Z"));
        for (String[] d : dispatches) {
            Handle hD = new Handle(H_INVOKESTATIC, OWNER, d[0], "(L" + d[1] + ";)V", false);
            reg.instructions.add(new FieldInsnNode(GETSTATIC, NEO, "EVENT_BUS", "L" + BUS + ";"));
            reg.instructions.add(new LdcInsnNode(Type.getType("L" + d[1] + ";")));
            reg.instructions.add(new InvokeDynamicInsnNode(
                "accept", "()L" + CONS + ";", LMF_BSM,
                Type.getMethodType("(Ljava/lang/Object;)V"),
                hD,
                Type.getMethodType("(L" + d[1] + ";)V")));
            reg.instructions.add(new MethodInsnNode(INVOKEINTERFACE, BUS, "addListener", "(Ljava/lang/Class;L" + CONS + ";)V", true));
        }
        reg.instructions.add(regDone);
        reg.instructions.add(fNew(new Object[] {}, new Object[] {}));
        reg.instructions.add(new InsnNode(RETURN));
        cn.methods.add(reg);

        // Atomic write helper: oalgo$writeTagAtomic(CompoundTag, Path)V
        MethodNode wr = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$writeTagAtomic", "(L" + TAG + ";L" + PATH + ";)V", null, null);
        InsnList wl = wr.instructions;
        LabelNode wTry = new LabelNode();
        LabelNode wEnd = new LabelNode();
        LabelNode wCatch = new LabelNode();
        LabelNode wDone = new LabelNode();
        wl.add(wTry);
        wl.add(new VarInsnNode(ALOAD, 1));
        wl.add(new VarInsnNode(ALOAD, 1));
        wl.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "getFileName", "()L" + PATH + ";", true));
        wl.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "toString", "()Ljava/lang/String;", true));
        wl.add(new InvokeDynamicInsnNode("makeConcatWithConstants", "(Ljava/lang/String;)Ljava/lang/String;",
            new Handle(H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;", false),
            "\u0001.tmp"));
        wl.add(new MethodInsnNode(INVOKEINTERFACE, PATH, "resolveSibling", "(Ljava/lang/String;)L" + PATH + ";", true));
        wl.add(new VarInsnNode(ASTORE, 2));
        wl.add(new VarInsnNode(ALOAD, 0));
        wl.add(new VarInsnNode(ALOAD, 2));
        wl.add(new MethodInsnNode(INVOKESTATIC, NBTIO, "writeCompressed", "(L" + TAG + ";L" + PATH + ";)V", false));
        wl.add(new VarInsnNode(ALOAD, 2));
        wl.add(new VarInsnNode(ALOAD, 1));
        wl.add(new InsnNode(ICONST_1));
        wl.add(new TypeInsnNode(ANEWARRAY, COPY_OPT));
        wl.add(new InsnNode(DUP));
        wl.add(new InsnNode(ICONST_0));
        wl.add(new FieldInsnNode(GETSTATIC, STD_COPY, "REPLACE_EXISTING", "L" + STD_COPY + ";"));
        wl.add(new InsnNode(AASTORE));
        wl.add(new MethodInsnNode(INVOKESTATIC, FILES, "move", "(L" + PATH + ";L" + PATH + ";[L" + COPY_OPT + ";)L" + PATH + ";", false));
        wl.add(new InsnNode(POP));
        wl.add(wEnd);
        wl.add(new JumpInsnNode(GOTO, wDone));
        wl.add(wCatch);
        wl.add(fNew(new Object[] {TAG, PATH}, new Object[] {THROW}));
        wl.add(new VarInsnNode(ASTORE, 2));
        wl.add(new FieldInsnNode(GETSTATIC, IF_MGR, "coreInterface", "Lminecrafttransportsimulator/mcinterface/IInterfaceCore;"));
        wl.add(new VarInsnNode(ALOAD, 2));
        wl.add(new MethodInsnNode(INVOKEVIRTUAL, THROW, "toString", "()Ljava/lang/String;", false));
        wl.add(new InvokeDynamicInsnNode("makeConcatWithConstants", "(Ljava/lang/String;)Ljava/lang/String;",
            new Handle(H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;", false),
            "Failed async save of mtsdata.dat: \u0001"));
        wl.add(new MethodInsnNode(INVOKEINTERFACE, "minecrafttransportsimulator/mcinterface/IInterfaceCore", "logError", "(Ljava/lang/String;)V", true));
        wl.add(wDone);
        wl.add(fNew(new Object[] {TAG, PATH}, new Object[] {}));
        wl.add(new InsnNode(RETURN));
        wr.tryCatchBlocks.add(new TryCatchBlockNode(wTry, wEnd, wCatch, THROW));
        cn.methods.add(wr);

        // Drain loop runnable on instance: oalgo$flushAsync()V
        MethodNode flush = new MethodNode(ACC_PRIVATE, "oalgo$flushAsync", "()V", null, null);
        InsnList fl = flush.instructions;
        LabelNode fLoop = new LabelNode();
        LabelNode fExit = new LabelNode();
        fl.add(fLoop);
        fl.add(fNew(new Object[] {OWNER}, new Object[] {}));
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pendingTag", "L" + TAG + ";"));
        fl.add(new VarInsnNode(ASTORE, 1));
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new InsnNode(ACONST_NULL));
        fl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$pendingTag", "L" + TAG + ";"));
        fl.add(new VarInsnNode(ALOAD, 1));
        fl.add(new JumpInsnNode(IFNULL, fExit));
        fl.add(new VarInsnNode(ALOAD, 1));
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "getDataFile", "()L" + FILE + ";", false));
        fl.add(new MethodInsnNode(INVOKEVIRTUAL, FILE, "toPath", "()L" + PATH + ";", false));
        fl.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$writeTagAtomic", "(L" + TAG + ";L" + PATH + ";)V", false));
        fl.add(new JumpInsnNode(GOTO, fLoop));
        fl.add(fExit);
        fl.add(fNew(new Object[] {OWNER, TAG}, new Object[] {}));
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$saveQueued", "L" + ATOMIC_BOOL + ";"));
        fl.add(new InsnNode(ICONST_0));
        fl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false));
        // Double-check if a new tag raced right before set(false)
        LabelNode fDone = new LabelNode();
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pendingTag", "L" + TAG + ";"));
        fl.add(new JumpInsnNode(IFNULL, fDone));
        fl.add(new VarInsnNode(ALOAD, 0));
        fl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$saveQueued", "L" + ATOMIC_BOOL + ";"));
        fl.add(new InsnNode(ICONST_0));
        fl.add(new InsnNode(ICONST_1));
        fl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "compareAndSet", "(ZZ)Z", false));
        fl.add(new JumpInsnNode(IFNE, fLoop));
        fl.add(fDone);
        fl.add(fNew(new Object[] {OWNER, TAG}, new Object[] {}));
        fl.add(new InsnNode(RETURN));
        cn.methods.add(flush);

        // Patch <init>: init oalgo$saveQueued and swap EVENT_BUS.register(this) -> oalgo$registerBusOnce()
        MethodNode init = requireMethod(cn, "<init>", "(L" + LEVEL + ";)V");
        AbstractInsnNode regCall = null;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEINTERFACE, BUS, "register", "(L" + OBJECT + ";)V")) {
                regCall = n;
                break;
            }
        }
        if (regCall == null) throw new IllegalStateException("EVENT_BUS.register(this) not found in WrapperWorld.<init>");
        AbstractInsnNode rLoad = prevReal(regCall.getPrevious());
        AbstractInsnNode rBus = prevReal(rLoad.getPrevious());
        if (!isVar(rLoad, ALOAD, 0) || !isField(rBus, GETSTATIC, NEO, "EVENT_BUS", "L" + BUS + ";")) {
            throw new IllegalStateException("Unexpected EVENT_BUS.register pattern in WrapperWorld.<init>");
        }
        InsnList initPatch = new InsnList();
        initPatch.add(new VarInsnNode(ALOAD, 0));
        initPatch.add(new TypeInsnNode(NEW, ATOMIC_BOOL));
        initPatch.add(new InsnNode(DUP));
        initPatch.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_BOOL, "<init>", "()V", false));
        initPatch.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$saveQueued", "L" + ATOMIC_BOOL + ";"));
        initPatch.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$registerBusOnce", "()V", false));
        init.instructions.insertBefore(rBus, initPatch);
        init.instructions.remove(rBus);
        init.instructions.remove(rLoad);
        init.instructions.remove(regCall);
        clearMethodMeta(init);

        // Patch onIVWorldUnload: flush pending tag synchronously + remove EVENT_BUS.unregister(this)
        MethodNode unload = requireMethod(cn, "onIVWorldUnload", "(L" + UNLOAD + ";)V");
        AbstractInsnNode unreg = null;
        for (AbstractInsnNode n = unload.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEINTERFACE, BUS, "unregister", "(L" + OBJECT + ";)V")) {
                unreg = n;
                break;
            }
        }
        if (unreg == null) throw new IllegalStateException("EVENT_BUS.unregister(this) not found in onIVWorldUnload");
        AbstractInsnNode uLoad = prevReal(unreg.getPrevious());
        AbstractInsnNode uBus = prevReal(uLoad.getPrevious());
        // Reuse existing return LabelNode after unregister(this) (bc 37) to avoid adjacent FrameNodes.
        LabelNode existingUnloadRet = null;
        for (AbstractInsnNode scan = unreg.getNext(); scan != null && scan.getOpcode() < 0; scan = scan.getNext()) {
            if (scan instanceof LabelNode ln) {
                existingUnloadRet = ln;
                break;
            }
        }
        LabelNode uNoPending = existingUnloadRet != null ? existingUnloadRet : new LabelNode();
        InsnList uFlush = new InsnList();
        uFlush.add(new VarInsnNode(ALOAD, 0));
        uFlush.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pendingTag", "L" + TAG + ";"));
        uFlush.add(new VarInsnNode(ASTORE, 2));
        uFlush.add(new VarInsnNode(ALOAD, 2));
        uFlush.add(new JumpInsnNode(IFNULL, uNoPending));
        uFlush.add(new VarInsnNode(ALOAD, 0));
        uFlush.add(new InsnNode(ACONST_NULL));
        uFlush.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$pendingTag", "L" + TAG + ";"));
        uFlush.add(new VarInsnNode(ALOAD, 2));
        uFlush.add(new VarInsnNode(ALOAD, 0));
        uFlush.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "getDataFile", "()L" + FILE + ";", false));
        uFlush.add(new MethodInsnNode(INVOKEVIRTUAL, FILE, "toPath", "()L" + PATH + ";", false));
        uFlush.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$writeTagAtomic", "(L" + TAG + ";L" + PATH + ";)V", false));
        if (existingUnloadRet == null) {
            uFlush.add(uNoPending);
            uFlush.add(fNew(new Object[] {OWNER, UNLOAD, TAG}, new Object[] {}));
        }
        unload.instructions.insertBefore(uBus, uFlush);
        unload.instructions.remove(uBus);
        unload.instructions.remove(uLoad);
        unload.instructions.remove(unreg);
        clearMethodMeta(unload);

        // Rewrite setData(String, IWrapperNBT) to snapshot tag & coalesce onto daemon writer thread
        MethodNode sd = requireMethod(cn, "setData", "(Ljava/lang/String;L" + IWNBT + ";)V");
        Handle hFlush = new Handle(H_INVOKESPECIAL, OWNER, "oalgo$flushAsync", "()V", false);
        InsnList sl = new InsnList();
        LabelNode sDone = new LabelNode();
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETFIELD, OWNER, "savedData", "L" + IWNBT + ";"));
        sl.add(new VarInsnNode(ALOAD, 1));
        sl.add(new VarInsnNode(ALOAD, 2));
        sl.add(new MethodInsnNode(INVOKEINTERFACE, IWNBT, "setData", "(Ljava/lang/String;L" + IWNBT + ";)V", true));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "isClient", "()Z", false));
        sl.add(new JumpInsnNode(IFNE, sDone));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETFIELD, OWNER, "savedData", "L" + IWNBT + ";"));
        sl.add(new TypeInsnNode(CHECKCAST, WNBT));
        sl.add(new FieldInsnNode(GETFIELD, WNBT, "tag", "L" + TAG + ";"));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, TAG, "copy", "()L" + TAG + ";", false));
        sl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$pendingTag", "L" + TAG + ";"));
        LabelNode sSend = new LabelNode();
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$saveQueued", "L" + ATOMIC_BOOL + ";"));
        sl.add(new InsnNode(ICONST_0));
        sl.add(new InsnNode(ICONST_1));
        sl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "compareAndSet", "(ZZ)Z", false));
        sl.add(new JumpInsnNode(IFEQ, sSend));
        sl.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$saveExecutor", "L" + EXEC_SVC + ";"));
        sl.add(new VarInsnNode(ALOAD, 0));
        sl.add(new InvokeDynamicInsnNode("run", "(L" + OWNER + ";)L" + RUNNABLE + ";", LMF_BSM,
            Type.getMethodType("()V"), hFlush, Type.getMethodType("()V")));
        sl.add(new MethodInsnNode(INVOKEINTERFACE, EXEC_SVC, "execute", "(L" + RUNNABLE + ";)V", true));
        sl.add(sSend);
        sl.add(fNew(new Object[] {OWNER, "java/lang/String", IWNBT}, new Object[] {}));
        sl.add(new FieldInsnNode(GETSTATIC, IF_MGR, "packetInterface", "L" + PKT_IF + ";"));
        sl.add(new TypeInsnNode(NEW, PKT_UPD));
        sl.add(new InsnNode(DUP));
        sl.add(new VarInsnNode(ALOAD, 1));
        sl.add(new VarInsnNode(ALOAD, 2));
        sl.add(new MethodInsnNode(INVOKESPECIAL, PKT_UPD, "<init>", "(Ljava/lang/String;L" + IWNBT + ";)V", false));
        sl.add(new MethodInsnNode(INVOKEINTERFACE, PKT_IF, "sendToAllClients", "(L" + PKT_BASE + ";)V", true));
        sl.add(sDone);
        sl.add(fNew(new Object[] {OWNER, "java/lang/String", IWNBT}, new Object[] {}));
        sl.add(new InsnNode(RETURN));
        sd.instructions = sl;
        sd.tryCatchBlocks = new ArrayList<>();
        clearMethodMeta(sd);
        return true;
    }

    // ==================== 1D. IV BuilderTileEntityFluidTank.tick ====================
    private static boolean patchIvFluidTank(ClassNode cn) {
        final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
        final String TXC = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
        MethodNode mn = requireMethod(cn, "tick", "()V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKESTATIC, TX, "openRoot", "()L" + TX + ";")) {
                InsnList rep = new InsnList();
                rep.add(new MethodInsnNode(INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TXC + ";", false));
                rep.add(new MethodInsnNode(INVOKESTATIC, TX, "open", "(L" + TXC + ";)L" + TX + ";", false));
                mn.instructions.insertBefore(n, rep);
                mn.instructions.remove(n);
                changed = true;
                break;
            }
        }
        return changed;
    }

    // ==================== 2. CC-Suite RayReceiverBlockEntity ====================
    private static boolean patchCcRayReceiver(ClassNode cn) {
        final String OWNER = "com/buuz135/dysoncubeproject/block/tile/RayReceiverBlockEntity";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
        final String ENERGY = "com/hrznstudio/titanium/component/energy/EnergyStorageComponent";
        final String HMAP = "java/util/HashMap";
        final String DSS = "com/buuz135/dysoncubeproject/world/DysonSphereStructure";
        final String FLOAT = "java/lang/Float";
        final String OBJ = "java/lang/Object";

        if (findField(cn, "oalgo$hasSyncedPitch") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$hasSyncedPitch", "Z", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$pitchDirty", "Z", null);
        addFieldIfMissing(cn, ACC_PRIVATE, "oalgo$lastSyncedPitch", "F", null);

        MethodNode mn = requireMethod(cn, "serverTick",
            "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";L" + OWNER + ";)V");

        // 1) Fast-path HashMap.get(dysonSphereId) before computeIfAbsent
        AbstractInsnNode cia = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, HMAP, "computeIfAbsent",
                "(L" + OBJ + ";Ljava/util/function/Function;)L" + OBJ + ";")) {
                cia = n;
                break;
            }
        }
        if (cia == null) throw new IllegalStateException("computeIfAbsent not found in RayReceiverBlockEntity.serverTick");
        AbstractInsnNode indy = prevReal(cia.getPrevious());
        // Helper: oalgo$getOrCreateSphere(HashMap, String) -> DysonSphereStructure
        MethodNode sphHelper = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getOrCreateSphere",
            "(L" + HMAP + ";Ljava/lang/String;)L" + DSS + ";", null, null);
        LabelNode sphHit = new LabelNode();
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        sphHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        sphHelper.instructions.add(new TypeInsnNode(CHECKCAST, DSS));
        sphHelper.instructions.add(new VarInsnNode(ASTORE, 2));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 2));
        sphHelper.instructions.add(new JumpInsnNode(IFNONNULL, sphHit));
        sphHelper.instructions.add(new TypeInsnNode(NEW, DSS));
        sphHelper.instructions.add(new InsnNode(DUP));
        sphHelper.instructions.add(new MethodInsnNode(INVOKESPECIAL, DSS, "<init>", "()V", false));
        sphHelper.instructions.add(new VarInsnNode(ASTORE, 2));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 2));
        sphHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        sphHelper.instructions.add(new InsnNode(POP));
        sphHelper.instructions.add(sphHit);
        sphHelper.instructions.add(fNew(new Object[] {HMAP, "java/lang/String", DSS}, new Object[] {}));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 2));
        sphHelper.instructions.add(new InsnNode(ARETURN));
        // Only apply if DysonSphereStructure has ()V; otherwise verify via existing lambda
        AbstractInsnNode nextCast = nextReal(cia.getNext());
        sphHelper.instructions.clear();
        // Safer: invoke existing lambda$serverTick$0(String) directly on miss!
        LabelNode sphHit2 = new LabelNode();
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        sphHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        sphHelper.instructions.add(new TypeInsnNode(CHECKCAST, DSS));
        sphHelper.instructions.add(new VarInsnNode(ASTORE, 2));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 2));
        sphHelper.instructions.add(new JumpInsnNode(IFNONNULL, sphHit2));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        sphHelper.instructions.add(new MethodInsnNode(INVOKESTATIC, OWNER, "lambda$serverTick$0", "(Ljava/lang/String;)L" + DSS + ";", false));
        sphHelper.instructions.add(new VarInsnNode(ASTORE, 2));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 0));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 1));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 2));
        sphHelper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, HMAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        sphHelper.instructions.add(new InsnNode(POP));
        sphHelper.instructions.add(sphHit2);
        sphHelper.instructions.add(fNew(new Object[] {HMAP, "java/lang/String", DSS}, new Object[] {}));
        sphHelper.instructions.add(new VarInsnNode(ALOAD, 2));
        sphHelper.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(sphHelper);

        mn.instructions.insertBefore(indy, new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$getOrCreateSphere",
            "(L" + HMAP + ";Ljava/lang/String;)L" + DSS + ";", false));
        mn.instructions.remove(indy);
        mn.instructions.remove(cia);
        if (nextCast instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && DSS.equals(ti.desc)) {
            mn.instructions.remove(nextCast);
        }

        // 2) Guard Energy.BLOCK capability lookup when energyStored <= 0
        AbstractInsnNode capGet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, LEVEL, "getCapability", null)) {
                capGet = n;
                break;
            }
        }
        if (capGet == null) throw new IllegalStateException("getCapability not found in RayReceiverBlockEntity.serverTick");
        AbstractInsnNode capStart = capGet;
        while (capStart != null && !isVar(capStart, ALOAD, 1)) capStart = capStart.getPrevious();
        AbstractInsnNode movePop = capGet;
        while (movePop != null && !isMethod(movePop, INVOKESTATIC,
            "net/neoforged/neoforge/transfer/energy/EnergyHandlerUtil", "move", null)) {
            movePop = movePop.getNext();
        }
        if (capStart == null || movePop == null) throw new IllegalStateException("Energy push range not found");
        AbstractInsnNode afterEnergy = movePop.getNext();
        if (afterEnergy.getOpcode() == POP) afterEnergy = afterEnergy.getNext();
        // Reuse existing target LabelNode after move/pop (from EnergyHandler null-check) and trim dead slot 5.
        LabelNode existingAfter = null;
        FrameNode existingFrame = null;
        for (AbstractInsnNode scan = afterEnergy; scan != null && scan.getOpcode() < 0; scan = scan.getNext()) {
            if (existingAfter == null && scan instanceof LabelNode ln) existingAfter = ln;
            if (scan instanceof FrameNode fn) {
                existingFrame = fn;
                break;
            }
        }
        LabelNode skipEnergy = existingAfter != null ? existingAfter : new LabelNode();
        InsnList eGuard = new InsnList();
        eGuard.add(new VarInsnNode(ALOAD, 0));
        eGuard.add(new FieldInsnNode(GETFIELD, OWNER, "energyStorageComponent", "L" + ENERGY + ";"));
        eGuard.add(new MethodInsnNode(INVOKEVIRTUAL, ENERGY, "getEnergyStored", "()I", false));
        eGuard.add(new JumpInsnNode(IFLE, skipEnergy));
        mn.instructions.insertBefore(capStart, eGuard);
        if (existingFrame != null) {
            mn.instructions.set(existingFrame, fNew(new Object[] {OWNER, LEVEL, BPOS, BSTATE, OWNER}, new Object[] {}));
            // Replace dead slot 5 (EnergyHandler) with TOP in subsequent frames so branch target frames match.
            final String EH = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
            for (AbstractInsnNode s = afterEnergy; s != null; s = s.getNext()) {
                if (s instanceof FrameNode fn && fn.local != null && fn.local.size() > 5 && EH.equals(fn.local.get(5))) {
                    List<Object> fixed = new ArrayList<>(fn.local);
                    fixed.set(5, TOP);
                    fn.local = fixed;
                }
            }
        } else {
            InsnList eEnd = new InsnList();
            if (existingAfter == null) eEnd.add(skipEnergy);
            eEnd.add(fNew(new Object[] {OWNER, LEVEL, BPOS, BSTATE, OWNER}, new Object[] {}));
            mn.instructions.insertBefore(afterEnergy, eEnd);
        }

        // 3) Replace unconditional syncObject(Float.valueOf(this.currentPitch)) with oalgo$maybeSyncPitch(level)
        MethodNode sp = new MethodNode(ACC_PRIVATE, "oalgo$maybeSyncPitch", "(L" + LEVEL + ";)V", null, null);
        InsnList spl = sp.instructions;
        LabelNode spDoSync = new LabelNode();
        LabelNode spCheckDirty = new LabelNode();
        LabelNode spRet = new LabelNode();
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$hasSyncedPitch", "Z"));
        spl.add(new JumpInsnNode(IFEQ, spDoSync));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new FieldInsnNode(GETFIELD, OWNER, "currentPitch", "F"));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$lastSyncedPitch", "F"));
        spl.add(new MethodInsnNode(INVOKESTATIC, FLOAT, "compare", "(FF)I", false));
        spl.add(new JumpInsnNode(IFEQ, spCheckDirty));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new InsnNode(ICONST_1));
        spl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$pitchDirty", "Z"));
        spl.add(spCheckDirty);
        spl.add(fNew(new Object[] {OWNER, LEVEL}, new Object[] {}));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pitchDirty", "Z"));
        spl.add(new JumpInsnNode(IFEQ, spRet));
        spl.add(new VarInsnNode(ALOAD, 1));
        spl.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        spl.add(new LdcInsnNode(10L));
        spl.add(new InsnNode(LREM));
        spl.add(new InsnNode(LCONST_0));
        spl.add(new InsnNode(LCMP));
        spl.add(new JumpInsnNode(IFNE, spRet));
        spl.add(spDoSync);
        spl.add(fNew(new Object[] {OWNER, LEVEL}, new Object[] {}));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new InsnNode(ICONST_1));
        spl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$hasSyncedPitch", "Z"));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new InsnNode(ICONST_0));
        spl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$pitchDirty", "Z"));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new FieldInsnNode(GETFIELD, OWNER, "currentPitch", "F"));
        spl.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$lastSyncedPitch", "F"));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new VarInsnNode(ALOAD, 0));
        spl.add(new FieldInsnNode(GETFIELD, OWNER, "currentPitch", "F"));
        spl.add(new MethodInsnNode(INVOKESTATIC, FLOAT, "valueOf", "(F)L" + FLOAT + ";", false));
        spl.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "syncObject", "(L" + OBJ + ";)V", false));
        spl.add(spRet);
        spl.add(fNew(new Object[] {OWNER, LEVEL}, new Object[] {}));
        spl.add(new InsnNode(RETURN));
        cn.methods.add(sp);

        AbstractInsnNode syncCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, OWNER, "syncObject", "(L" + OBJ + ";)V")) {
                syncCall = n;
                break;
            }
        }
        if (syncCall == null) throw new IllegalStateException("syncObject not found in RayReceiverBlockEntity.serverTick");
        AbstractInsnNode sStart = syncCall;
        for (int i = 0; i < 6; i++) {
            sStart = prevReal(sStart.getPrevious());
            if (isVar(sStart, ALOAD, 0) && isVar(prevReal(sStart.getNext()), ALOAD, 0)) break;
        }
        AbstractInsnNode sc = sStart;
        AbstractInsnNode sStop = syncCall.getNext();
        while (sc != sStop) {
            AbstractInsnNode nxt = sc.getNext();
            mn.instructions.remove(sc);
            sc = nxt;
        }
        InsnList callMaybe = new InsnList();
        callMaybe.add(new VarInsnNode(ALOAD, 0));
        callMaybe.add(new VarInsnNode(ALOAD, 1));
        callMaybe.add(new MethodInsnNode(INVOKESPECIAL, OWNER, "oalgo$maybeSyncPitch", "(L" + LEVEL + ";)V", false));
        mn.instructions.insertBefore(sStop, callMaybe);
        clearMethodMeta(mn);
        return true;
    }

    // ==================== 3A. Immersive-Suite TickScheduler ====================
    private static boolean patchImTickScheduler(ClassNode cn) {
        final String OWNER = "net/conczin/immersive_optimization/TickScheduler";
        final String I2I = "it/unimi/dsi/fastutil/ints/Int2IntOpenHashMap";
        final String THREAD = "java/lang/Thread";
        final String SERVER = "net/minecraft/server/MinecraftServer";
        final String LDATA = "net/conczin/immersive_optimization/TickScheduler$LevelData";
        final String SL = "net/minecraft/server/level/ServerLevel";

        if (findField(cn, "oalgo$EMPTY_PRIORITIES") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "oalgo$EMPTY_PRIORITIES", "L" + I2I + ";", null);
        addFieldIfMissing(cn, ACC_PUBLIC | ACC_STATIC | ACC_VOLATILE, "oalgo$worker", "L" + THREAD + ";", null);

        MethodNode clinit = ensureClinit(cn);
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, I2I));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, I2I, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$EMPTY_PRIORITIES", "L" + I2I + ";"));
        insertBeforeReturns(clinit, cl);

        // setServer: store started thread in oalgo$worker (reset() interrupts previous one first)
        MethodNode setSrv = requireMethod(cn, "setServer", "(L" + SERVER + ";)V");
        AbstractInsnNode startCall = null;
        for (AbstractInsnNode n = setSrv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, THREAD, "start", "()V")) {
                startCall = n;
                break;
            }
        }
        if (startCall == null) throw new IllegalStateException("Thread.start() not found in TickScheduler.setServer");
        InsnList saveThr = new InsnList();
        saveThr.add(new VarInsnNode(ALOAD, 1));
        saveThr.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$worker", "L" + THREAD + ";"));
        setSrv.instructions.insertBefore(startCall, saveThr);

        // reset(): interrupt & clear prior worker thread
        MethodNode reset = requireMethod(cn, "reset", "()V");
        InsnList stopPrev = new InsnList();
        LabelNode noPrev = new LabelNode();
        stopPrev.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$worker", "L" + THREAD + ";"));
        stopPrev.add(new VarInsnNode(ASTORE, 1));
        stopPrev.add(new InsnNode(ACONST_NULL));
        stopPrev.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$worker", "L" + THREAD + ";"));
        stopPrev.add(new VarInsnNode(ALOAD, 1));
        stopPrev.add(new JumpInsnNode(IFNULL, noPrev));
        stopPrev.add(new VarInsnNode(ALOAD, 1));
        stopPrev.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "interrupt", "()V", false));
        stopPrev.add(noPrev);
        stopPrev.add(fNew(new Object[] {OWNER, THREAD}, new Object[] {}));
        reset.instructions.insert(stopPrev);
        clearMethodMeta(reset);

        // tickLevel: reuse oalgo$EMPTY_PRIORITIES when !enableEntities
        MethodNode tl = requireMethod(cn, "tickLevel", "(L" + SL + ";)V");
        for (AbstractInsnNode n = tl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && I2I.equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                AbstractInsnNode put = init != null ? nextReal(init.getNext()) : null;
                if (dup != null && dup.getOpcode() == DUP
                    && isMethod(init, INVOKESPECIAL, I2I, "<init>", "()V")
                    && isField(put, PUTFIELD, LDATA, "priorities", "L" + I2I + ";")) {
                    tl.instructions.insertBefore(ti, new FieldInsnNode(GETSTATIC, OWNER, "oalgo$EMPTY_PRIORITIES", "L" + I2I + ";"));
                    tl.instructions.remove(ti);
                    tl.instructions.remove(dup);
                    tl.instructions.remove(init);
                    break;
                }
            }
        }
        clearMethodMeta(tl);
        return true;
    }

    // ==================== 3B. Immersive-Suite TickScheduler$Worker ====================
    private static boolean patchImTickSchedulerWorker(ClassNode cn) {
        final String OWNER = "net/conczin/immersive_optimization/TickScheduler$Worker";
        final String SCHED = "net/conczin/immersive_optimization/TickScheduler";
        final String SERVER = "net/minecraft/server/MinecraftServer";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String THREAD = "java/lang/Thread";
        final String ATOMIC = "java/util/concurrent/atomic/AtomicBoolean";
        final String LOG = "org/slf4j/Logger";
        final String CONST = "net/conczin/immersive_optimization/Constants";
        final String RUNNABLE = "java/lang/Runnable";
        final String MAP = "java/util/Map";
        final String COLL = "java/util/Collection";
        final String ITER = "java/util/Iterator";
        final String THROW = "java/lang/Throwable";
        final String EXC = "java/lang/Exception";
        final String IEXC = "java/lang/InterruptedException";

        if (findField(cn, "oalgo$pending") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_FINAL, "oalgo$pending", "L" + ATOMIC + ";", null);

        MethodNode init = requireMethod(cn, "<init>", "(L" + SCHED + ";L" + SERVER + ";)V");
        InsnList ip = new InsnList();
        ip.add(new VarInsnNode(ALOAD, 0));
        ip.add(new TypeInsnNode(NEW, ATOMIC));
        ip.add(new InsnNode(DUP));
        ip.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC, "<init>", "()V", false));
        ip.add(new FieldInsnNode(PUTFIELD, OWNER, "oalgo$pending", "L" + ATOMIC + ";"));
        insertBeforeReturns(init, ip);

        // Server-thread tick runner: oalgo$runOnServer()V
        MethodNode ros = new MethodNode(ACC_PRIVATE, "oalgo$runOnServer", "()V", null, null);
        InsnList rsl = ros.instructions;
        LabelNode tStart = new LabelNode();
        LabelNode tEnd = new LabelNode();
        LabelNode tCatchExc = new LabelNode();
        LabelNode tFin = new LabelNode();
        LabelNode rLoop = new LabelNode();
        LabelNode rExit = new LabelNode();
        LabelNode rRet = new LabelNode();
        rsl.add(tStart);
        rsl.add(new VarInsnNode(ALOAD, 0));
        rsl.add(new FieldInsnNode(GETFIELD, OWNER, "server", "L" + SERVER + ";"));
        rsl.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER, "isRunning", "()Z", false));
        rsl.add(new JumpInsnNode(IFEQ, rExit));
        rsl.add(new VarInsnNode(ALOAD, 0));
        rsl.add(new FieldInsnNode(GETFIELD, OWNER, "scheduler", "L" + SCHED + ";"));
        rsl.add(new FieldInsnNode(GETFIELD, SCHED, "knownLevels", "L" + MAP + ";"));
        rsl.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "values", "()L" + COLL + ";", true));
        rsl.add(new MethodInsnNode(INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        rsl.add(new VarInsnNode(ASTORE, 1));
        rsl.add(rLoop);
        rsl.add(fNew(new Object[] {OWNER, ITER}, new Object[] {}));
        rsl.add(new VarInsnNode(ALOAD, 1));
        rsl.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        rsl.add(new JumpInsnNode(IFEQ, rExit));
        rsl.add(new VarInsnNode(ALOAD, 1));
        rsl.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        rsl.add(new TypeInsnNode(CHECKCAST, SL));
        rsl.add(new VarInsnNode(ASTORE, 2));
        rsl.add(new VarInsnNode(ALOAD, 0));
        rsl.add(new FieldInsnNode(GETFIELD, OWNER, "scheduler", "L" + SCHED + ";"));
        rsl.add(new VarInsnNode(ALOAD, 2));
        rsl.add(new MethodInsnNode(INVOKEVIRTUAL, SCHED, "tickLevel", "(L" + SL + ";)V", false));
        rsl.add(new JumpInsnNode(GOTO, rLoop));
        rsl.add(rExit);
        rsl.add(fNew(new Object[] {OWNER}, new Object[] {}));
        rsl.add(tEnd);
        rsl.add(new VarInsnNode(ALOAD, 0));
        rsl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pending", "L" + ATOMIC + ";"));
        rsl.add(new InsnNode(ICONST_0));
        rsl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC, "set", "(Z)V", false));
        rsl.add(new JumpInsnNode(GOTO, rRet));

        rsl.add(tCatchExc);
        rsl.add(fNew(new Object[] {OWNER}, new Object[] {EXC}));
        rsl.add(new VarInsnNode(ASTORE, 1));
        rsl.add(new FieldInsnNode(GETSTATIC, CONST, "LOG", "L" + LOG + ";"));
        rsl.add(new LdcInsnNode("Immersive Optimization tick error: {}"));
        rsl.add(new VarInsnNode(ALOAD, 1));
        rsl.add(new MethodInsnNode(INVOKEVIRTUAL, EXC, "toString", "()Ljava/lang/String;", false));
        rsl.add(new MethodInsnNode(INVOKEINTERFACE, LOG, "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        rsl.add(new VarInsnNode(ALOAD, 0));
        rsl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pending", "L" + ATOMIC + ";"));
        rsl.add(new InsnNode(ICONST_0));
        rsl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC, "set", "(Z)V", false));
        rsl.add(new JumpInsnNode(GOTO, rRet));

        rsl.add(tFin);
        rsl.add(fNew(new Object[] {OWNER}, new Object[] {THROW}));
        rsl.add(new VarInsnNode(ASTORE, 3));
        rsl.add(new VarInsnNode(ALOAD, 0));
        rsl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pending", "L" + ATOMIC + ";"));
        rsl.add(new InsnNode(ICONST_0));
        rsl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC, "set", "(Z)V", false));
        rsl.add(new VarInsnNode(ALOAD, 3));
        rsl.add(new InsnNode(ATHROW));

        rsl.add(rRet);
        rsl.add(fNew(new Object[] {OWNER}, new Object[] {}));
        rsl.add(new InsnNode(RETURN));
        ros.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tCatchExc, EXC));
        ros.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tCatchExc, tFin, null));
        ros.tryCatchBlocks.add(new TryCatchBlockNode(tCatchExc, tFin, tFin, null));
        cn.methods.add(ros);

        // Rewrite Worker.run(): submit oalgo$runOnServer onto server thread every 500ms if not already queued
        MethodNode run = requireMethod(cn, "run", "()V");
        Handle hRos = new Handle(H_INVOKESPECIAL, OWNER, "oalgo$runOnServer", "()V", false);
        InsnList wl = new InsnList();
        LabelNode loop = new LabelNode();
        LabelNode sleepLbl = new LabelNode();
        LabelNode sStart = new LabelNode();
        LabelNode sEnd = new LabelNode();
        LabelNode sCatch = new LabelNode();
        LabelNode exit = new LabelNode();
        wl.add(loop);
        wl.add(fNew(new Object[] {OWNER}, new Object[] {}));
        wl.add(new VarInsnNode(ALOAD, 0));
        wl.add(new FieldInsnNode(GETFIELD, OWNER, "server", "L" + SERVER + ";"));
        wl.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER, "isRunning", "()Z", false));
        wl.add(new JumpInsnNode(IFEQ, exit));
        wl.add(new VarInsnNode(ALOAD, 0));
        wl.add(new FieldInsnNode(GETFIELD, OWNER, "oalgo$pending", "L" + ATOMIC + ";"));
        wl.add(new InsnNode(ICONST_0));
        wl.add(new InsnNode(ICONST_1));
        wl.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC, "compareAndSet", "(ZZ)Z", false));
        wl.add(new JumpInsnNode(IFEQ, sleepLbl));
        wl.add(new VarInsnNode(ALOAD, 0));
        wl.add(new FieldInsnNode(GETFIELD, OWNER, "server", "L" + SERVER + ";"));
        wl.add(new VarInsnNode(ALOAD, 0));
        wl.add(new InvokeDynamicInsnNode("run", "(L" + OWNER + ";)L" + RUNNABLE + ";", LMF_BSM,
            Type.getMethodType("()V"), hRos, Type.getMethodType("()V")));
        wl.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER, "executeIfPossible", "(L" + RUNNABLE + ";)V", false));
        wl.add(sleepLbl);
        wl.add(fNew(new Object[] {OWNER}, new Object[] {}));
        wl.add(sStart);
        wl.add(new LdcInsnNode(500L));
        wl.add(new MethodInsnNode(INVOKESTATIC, THREAD, "sleep", "(J)V", false));
        wl.add(sEnd);
        wl.add(new JumpInsnNode(GOTO, loop));
        wl.add(sCatch);
        wl.add(fNew(new Object[] {OWNER}, new Object[] {IEXC}));
        wl.add(new InsnNode(POP));
        wl.add(new MethodInsnNode(INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        wl.add(new MethodInsnNode(INVOKEVIRTUAL, THREAD, "interrupt", "()V", false));
        wl.add(exit);
        wl.add(fNew(new Object[] {OWNER}, new Object[] {}));
        wl.add(new FieldInsnNode(GETSTATIC, CONST, "LOG", "L" + LOG + ";"));
        wl.add(new LdcInsnNode("Shutting down Immersive Optimization worker"));
        wl.add(new MethodInsnNode(INVOKEINTERFACE, LOG, "info", "(Ljava/lang/String;)V", true));
        wl.add(new InsnNode(RETURN));
        run.instructions = wl;
        run.tryCatchBlocks = new ArrayList<>();
        run.tryCatchBlocks.add(new TryCatchBlockNode(sStart, sEnd, sCatch, IEXC));
        clearMethodMeta(run);
        return true;
    }

    // ==================== 4A. SecurityCraft ClaymoreBlockEntity ====================
    private static boolean patchScClaymore(ClassNode cn) {
        final String OWNER = "net/geforcemods/securitycraft/blockentities/ClaymoreBlockEntity";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
        final String LIST = "java/util/List";
        final String LIV = "net/minecraft/world/entity/LivingEntity";

        MethodNode mn = requireMethod(cn, "tick", "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";)V");
        AbstractInsnNode streamCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEINTERFACE, LIST, "stream", "()Ljava/util/stream/Stream;")) {
                streamCall = n;
                break;
            }
        }
        if (streamCall == null) return false;

        // 1) Throttle entity scan right after cooldown != 0 check (right before invokevirtual getTargetingMode)
        AbstractInsnNode getMode = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEVIRTUAL, OWNER, "getTargetingMode", "()Lnet/geforcemods/securitycraft/misc/TargetingMode;")) {
                getMode = prevReal(n.getPrevious());
                break;
            }
        }
        if (getMode == null) throw new IllegalStateException("getTargetingMode not found in ClaymoreBlockEntity.tick");
        LabelNode skipScan = new LabelNode();
        InsnList th = new InsnList();
        th.add(new VarInsnNode(ALOAD, 1));
        th.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        th.add(new VarInsnNode(ALOAD, 2));
        th.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "hashCode", "()I", false));
        th.add(new InsnNode(I2L));
        th.add(new InsnNode(LADD));
        th.add(new LdcInsnNode(3L));
        th.add(new InsnNode(LAND));
        th.add(new InsnNode(LCONST_0));
        th.add(new InsnNode(LCMP));
        th.add(new JumpInsnNode(IFNE, skipScan));
        mn.instructions.insertBefore(getMode, th);

        // 2) Replace stream().findFirst().ifPresent(lambda$tick$1) with indexed check + direct call
        AbstractInsnNode ifPres = streamCall;
        while (ifPres != null && !isMethod(ifPres, INVOKEVIRTUAL, "java/util/Optional", "ifPresent", "(Ljava/util/function/Consumer;)V")) {
            ifPres = ifPres.getNext();
        }
        if (ifPres == null) throw new IllegalStateException("Optional.ifPresent not found in ClaymoreBlockEntity.tick");
        AbstractInsnNode stop = ifPres.getNext();
        AbstractInsnNode cur = streamCall;
        while (cur != stop) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(ASTORE, 7));
        rep.add(new VarInsnNode(ALOAD, 7));
        rep.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        rep.add(new JumpInsnNode(IFNE, skipScan));
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new VarInsnNode(ALOAD, 1));
        rep.add(new VarInsnNode(ALOAD, 7));
        rep.add(new InsnNode(ICONST_0));
        rep.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        rep.add(new TypeInsnNode(CHECKCAST, LIV));
        rep.add(new MethodInsnNode(INVOKESPECIAL, OWNER, "lambda$tick$1", "(L" + LEVEL + ";L" + LIV + ";)V", false));
        boolean hasFrameAtStop = false;
        for (AbstractInsnNode scan = stop; scan != null && scan.getOpcode() < 0; scan = scan.getNext()) {
            if (scan instanceof LabelNode ln && !hasFrameAtStop) {
                // Keep single frame when reusing target label
            }
            if (scan instanceof FrameNode) {
                hasFrameAtStop = true;
                break;
            }
        }
        rep.add(skipScan);
        if (!hasFrameAtStop) {
            rep.add(fNew(new Object[] {OWNER, LEVEL, BPOS, BSTATE}, new Object[] {}));
        }
        mn.instructions.insertBefore(stop, rep);
        clearMethodMeta(mn);
        return true;
    }

    // ==================== 4B. SecurityCraft SecurityCameraBlockEntity ====================
    private static boolean patchScCamera(ClassNode cn) {
        final String OWNER = "net/geforcemods/securitycraft/blockentities/SecurityCameraBlockEntity";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String SCC = "net/minecraft/server/level/ServerChunkCache";
        final String CMAP = "net/minecraft/server/level/ChunkMap";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
        final String CPOS = "net/minecraft/world/level/ChunkPos";
        final String LIST = "java/util/List";

        MethodNode mn = requireMethod(cn, "tick", "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";)V");
        AbstractInsnNode ldc20 = null;
        AbstractInsnNode sendUpd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Long.valueOf(20L).equals(li.cst)) {
                ldc20 = n;
            }
            if (isMethod(n, INVOKEVIRTUAL, LEVEL, "sendBlockUpdated", null)) {
                sendUpd = n;
                break;
            }
        }
        if (sendUpd == null) throw new IllegalStateException("sendBlockUpdated not found in SecurityCameraBlockEntity.tick");
        if (ldc20 == null) return false; // already patched

        ((LdcInsnNode) ldc20).cst = 200L;

        // Guard sendBlockUpdated with !((ServerLevel) level).getChunkSource().chunkMap.getPlayers(ChunkPos.containing(pos), false).isEmpty()
        AbstractInsnNode sStart = prevReal(sendUpd.getPrevious()); // iconst_2
        for (int i = 0; i < 4; i++) sStart = prevReal(sStart.getPrevious()); // aload 1
        AbstractInsnNode sEnd = sendUpd.getNext();
        LabelNode existingRet = null;
        for (AbstractInsnNode scan = sEnd; scan != null && scan.getOpcode() < 0; scan = scan.getNext()) {
            if (scan instanceof LabelNode ln) {
                existingRet = ln;
                break;
            }
        }
        LabelNode skipSync = existingRet != null ? existingRet : new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new TypeInsnNode(CHECKCAST, SL));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, SL, "getChunkSource", "()L" + SCC + ";", false));
        guard.add(new FieldInsnNode(GETFIELD, SCC, "chunkMap", "L" + CMAP + ";"));
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new MethodInsnNode(INVOKESTATIC, CPOS, "containing", "(L" + BPOS + ";)L" + CPOS + ";", false));
        guard.add(new InsnNode(ICONST_0));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, CMAP, "getPlayers", "(L" + CPOS + ";Z)L" + LIST + ";", false));
        guard.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(IFNE, skipSync));
        mn.instructions.insertBefore(sStart, guard);
        if (existingRet == null) {
            InsnList after = new InsnList();
            after.add(skipSync);
            after.add(fNew(new Object[] {OWNER, LEVEL, BPOS, BSTATE}, new Object[] {}));
            mn.instructions.insertBefore(sEnd, after);
        }
        clearMethodMeta(mn);
        return true;
    }

    // ==================== 4C. SecurityCraft SonicSecuritySystemBlockEntity ====================
    private static boolean patchScSonic(ClassNode cn) {
        final String OWNER = "net/geforcemods/securitycraft/blockentities/SonicSecuritySystemBlockEntity";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
        final String LIST = "java/util/List";
        final String ALIST = "java/util/ArrayList";
        final String GPOS = "net/minecraft/core/GlobalPos";
        final String ITER = "java/util/Iterator";

        MethodNode mn = requireMethod(cn, "tick", "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";)V");
        AbstractInsnNode streamCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEINTERFACE, LIST, "stream", "()Ljava/util/stream/Stream;")) {
                streamCall = n;
                break;
            }
        }
        if (streamCall == null) return false;

        // Add helper: oalgo$allNull(List)Z
        if (findMethod(cn, "oalgo$allNull", "(L" + LIST + ";)Z") == null) {
            MethodNode an = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$allNull", "(L" + LIST + ";)Z", null, null);
            LabelNode aLoop = new LabelNode();
            LabelNode aTrue = new LabelNode();
            an.instructions.add(new InsnNode(ICONST_0));
            an.instructions.add(new VarInsnNode(ISTORE, 1));
            an.instructions.add(new VarInsnNode(ALOAD, 0));
            an.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            an.instructions.add(new VarInsnNode(ISTORE, 2));
            an.instructions.add(aLoop);
            an.instructions.add(fNew(new Object[] {LIST, INTEGER, INTEGER}, new Object[] {}));
            an.instructions.add(new VarInsnNode(ILOAD, 1));
            an.instructions.add(new VarInsnNode(ILOAD, 2));
            an.instructions.add(new JumpInsnNode(IF_ICMPGE, aTrue));
            an.instructions.add(new VarInsnNode(ALOAD, 0));
            an.instructions.add(new VarInsnNode(ILOAD, 1));
            an.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            LabelNode aNext = new LabelNode();
            an.instructions.add(new JumpInsnNode(IFNULL, aNext));
            an.instructions.add(new InsnNode(ICONST_0));
            an.instructions.add(new InsnNode(IRETURN));
            an.instructions.add(aNext);
            an.instructions.add(fNew(new Object[] {LIST, INTEGER, INTEGER}, new Object[] {}));
            an.instructions.add(new IincInsnNode(1, 1));
            an.instructions.add(new JumpInsnNode(GOTO, aLoop));
            an.instructions.add(aTrue);
            an.instructions.add(fNew(new Object[] {LIST, INTEGER, INTEGER}, new Object[] {}));
            an.instructions.add(new InsnNode(ICONST_1));
            an.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(an);
        }

        // 1) Replace linkedBlocks.stream().allMatch(...) with oalgo$allNull(linkedBlocks)
        AbstractInsnNode allMatch = streamCall;
        while (allMatch != null && !isMethod(allMatch, INVOKEINTERFACE, "java/util/stream/Stream", "allMatch", null)) {
            allMatch = allMatch.getNext();
        }
        if (allMatch == null) throw new IllegalStateException("allMatch not found in SonicSecuritySystemBlockEntity.tick");
        AbstractInsnNode sStop = allMatch.getNext();
        AbstractInsnNode sc = streamCall;
        while (sc != sStop) {
            AbstractInsnNode nxt = sc.getNext();
            mn.instructions.remove(sc);
            sc = nxt;
        }
        mn.instructions.insertBefore(sStop, new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$allNull", "(L" + LIST + ";)Z", false));

        // 2) Replace unconditional new ArrayList() + delink-loop sync() with lazy helper call
        // Locate `new ArrayList(); dup; invokespecial <init>; astore 4` through the end of the delink loop
        AbstractInsnNode newAl = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ALIST.equals(ti.desc)) {
                newAl = ti;
                break;
            }
        }
        if (newAl == null) throw new IllegalStateException("new ArrayList not found in SonicSecuritySystemBlockEntity.tick");
        // Find `aload 0; getfield emitsPings` which follows the delink loop
        AbstractInsnNode afterDelink = null;
        for (AbstractInsnNode n = newAl; n != null; n = n.getNext()) {
            if (isField(n, GETFIELD, OWNER, "emitsPings", "Z")) {
                afterDelink = prevReal(n.getPrevious());
                break;
            }
        }
        if (afterDelink == null) throw new IllegalStateException("emitsPings not found after delink loop");

        // Create clean helper: oalgo$pruneLinks(Level)V — lazy ArrayList + single sync() after loop
        if (findMethod(cn, "oalgo$pruneLinks", "(L" + LEVEL + ";)V") == null) {
            MethodNode pl = new MethodNode(ACC_PRIVATE, "oalgo$pruneLinks", "(L" + LEVEL + ";)V", null, null);
            InsnList pll = pl.instructions;
            LabelNode pLoop = new LabelNode();
            LabelNode pNext = new LabelNode();
            LabelNode pAfterLoop = new LabelNode();
            LabelNode pDelinkLoop = new LabelNode();
            LabelNode pDone = new LabelNode();
            pll.add(new InsnNode(ACONST_NULL));
            pll.add(new VarInsnNode(ASTORE, 2)); // toRemove
            pll.add(new InsnNode(ICONST_0));
            pll.add(new VarInsnNode(ISTORE, 3)); // i
            pll.add(new VarInsnNode(ALOAD, 0));
            pll.add(new FieldInsnNode(GETFIELD, OWNER, "linkedBlocks", "L" + LIST + ";"));
            pll.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            pll.add(new VarInsnNode(ISTORE, 4)); // n
            pll.add(pLoop);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST, INTEGER, INTEGER}, new Object[] {}));
            pll.add(new VarInsnNode(ILOAD, 3));
            pll.add(new VarInsnNode(ILOAD, 4));
            pll.add(new JumpInsnNode(IF_ICMPGE, pAfterLoop));
            pll.add(new VarInsnNode(ALOAD, 0));
            pll.add(new FieldInsnNode(GETFIELD, OWNER, "linkedBlocks", "L" + LIST + ";"));
            pll.add(new VarInsnNode(ILOAD, 3));
            pll.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
            pll.add(new TypeInsnNode(CHECKCAST, GPOS));
            pll.add(new VarInsnNode(ASTORE, 5));
            pll.add(new VarInsnNode(ALOAD, 5));
            pll.add(new JumpInsnNode(IFNULL, pNext));
            pll.add(new VarInsnNode(ALOAD, 5));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, GPOS, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            pll.add(new VarInsnNode(ALOAD, 1));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            pll.add(new JumpInsnNode(IFEQ, pNext));
            pll.add(new VarInsnNode(ALOAD, 1));
            pll.add(new VarInsnNode(ALOAD, 5));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, GPOS, "pos", "()L" + BPOS + ";", false));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
            pll.add(new JumpInsnNode(IFEQ, pNext));
            pll.add(new VarInsnNode(ALOAD, 1));
            pll.add(new VarInsnNode(ALOAD, 5));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, GPOS, "pos", "()L" + BPOS + ";", false));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
            pll.add(new TypeInsnNode(INSTANCEOF, "net/geforcemods/securitycraft/api/ILockable"));
            pll.add(new JumpInsnNode(IFNE, pNext));
            LabelNode hasList = new LabelNode();
            pll.add(new VarInsnNode(ALOAD, 2));
            pll.add(new JumpInsnNode(IFNONNULL, hasList));
            pll.add(new TypeInsnNode(NEW, ALIST));
            pll.add(new InsnNode(DUP));
            pll.add(new MethodInsnNode(INVOKESPECIAL, ALIST, "<init>", "()V", false));
            pll.add(new VarInsnNode(ASTORE, 2));
            pll.add(hasList);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST, INTEGER, INTEGER, GPOS}, new Object[] {}));
            pll.add(new VarInsnNode(ALOAD, 2));
            pll.add(new VarInsnNode(ALOAD, 5));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, ALIST, "add", "(Ljava/lang/Object;)Z", false));
            pll.add(new InsnNode(POP));
            pll.add(pNext);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST, INTEGER, INTEGER}, new Object[] {}));
            pll.add(new IincInsnNode(3, 1));
            pll.add(new JumpInsnNode(GOTO, pLoop));
            pll.add(pAfterLoop);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST, INTEGER, INTEGER}, new Object[] {}));
            pll.add(new VarInsnNode(ALOAD, 2));
            pll.add(new JumpInsnNode(IFNULL, pDone));
            pll.add(new InsnNode(ICONST_0));
            pll.add(new VarInsnNode(ISTORE, 3));
            pll.add(new VarInsnNode(ALOAD, 2));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, ALIST, "size", "()I", false));
            pll.add(new VarInsnNode(ISTORE, 4));
            pll.add(pDelinkLoop);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST, INTEGER, INTEGER}, new Object[] {}));
            pll.add(new VarInsnNode(ILOAD, 3));
            pll.add(new VarInsnNode(ILOAD, 4));
            LabelNode pSync = new LabelNode();
            pll.add(new JumpInsnNode(IF_ICMPGE, pSync));
            pll.add(new VarInsnNode(ALOAD, 0));
            pll.add(new VarInsnNode(ALOAD, 2));
            pll.add(new VarInsnNode(ILOAD, 3));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, ALIST, "get", "(I)Ljava/lang/Object;", false));
            pll.add(new TypeInsnNode(CHECKCAST, GPOS));
            pll.add(new InsnNode(ICONST_0));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "delink", "(L" + GPOS + ";Z)V", false));
            pll.add(new IincInsnNode(3, 1));
            pll.add(new JumpInsnNode(GOTO, pDelinkLoop));
            pll.add(pSync);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST, INTEGER, INTEGER}, new Object[] {}));
            pll.add(new VarInsnNode(ALOAD, 0));
            pll.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "sync", "()V", false));
            pll.add(pDone);
            pll.add(fNew(new Object[] {OWNER, LEVEL, ALIST}, new Object[] {}));
            pll.add(new InsnNode(RETURN));
            cn.methods.add(pl);
        }

        AbstractInsnNode pc = newAl;
        while (pc != afterDelink) {
            AbstractInsnNode nxt = pc.getNext();
            mn.instructions.remove(pc);
            pc = nxt;
        }
        InsnList callPrune = new InsnList();
        callPrune.add(new VarInsnNode(ALOAD, 0));
        callPrune.add(new VarInsnNode(ALOAD, 1));
        callPrune.add(new MethodInsnNode(INVOKESPECIAL, OWNER, "oalgo$pruneLinks", "(L" + LEVEL + ";)V", false));
        mn.instructions.insertBefore(afterDelink, callPrune);
        // Strip dead ArrayList slot 4 from any post-delink FrameNodes (e.g. bc 223 after emitsPings/isRecording).
        for (AbstractInsnNode s = afterDelink; s != null; s = s.getNext()) {
            if (s instanceof FrameNode fn && fn.local != null && fn.local.size() > 4 && ALIST.equals(fn.local.get(4))) {
                List<Object> trimmed = new ArrayList<>(fn.local.subList(0, 4));
                fn.local = trimmed;
            }
        }
        clearMethodMeta(mn);
        return true;
    }

    // ==================== 4D. SecurityCraft SecureRedstoneInterfaceBlockEntity ====================
    private static boolean patchScRedstoneInterface(ClassNode cn) {
        final String LEVEL = "net/minecraft/world/level/Level";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
        boolean changed = false;

        MethodNode tick = requireMethod(cn, "tick", "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";)V");
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Long.valueOf(5L).equals(li.cst)) {
                li.cst = 15L;
                changed = true;
                break;
            }
        }

        MethodNode trail = requireMethod(cn, "showParticleTrail", null);
        for (AbstractInsnNode n = trail.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Double.valueOf(6.0d).equals(li.cst)) {
                li.cst = 2.0d;
                AbstractInsnNode dmul = nextReal(n.getNext());
                if (dmul != null && dmul.getOpcode() == DMUL) {
                    InsnList cap = new InsnList();
                    cap.add(new LdcInsnNode(64.0d));
                    cap.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
                    trail.instructions.insert(dmul, cap);
                }
                changed = true;
                break;
            }
        }
        return changed;
    }

    // ==================== 4E. SecurityCraft SaltData ====================
    private static boolean patchScSaltData(ClassNode cn) {
        final String OWNER = "net/geforcemods/securitycraft/misc/SaltData";
        final String UUID = "java/util/UUID";
        final String[] methods = {"containsKey", "setKeyInUse", "isKeyInUse", "getSalt", "putSalt", "removeSalt"};
        boolean changed = false;

        for (String mname : methods) {
            MethodNode mn = findMethod(cn, mname, null);
            if (mn == null) throw new IllegalStateException("Missing SaltData." + mname);
            // Idempotency marker: check if first real insns check `instance == null`
            AbstractInsnNode first = nextReal(mn.instructions.getFirst());
            if (isField(first, GETSTATIC, OWNER, "instance", "L" + OWNER + ";")) {
                AbstractInsnNode n2 = nextReal(first.getNext());
                if (n2 instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) continue;
            }
            InsnList g = new InsnList();
            LabelNode ok = new LabelNode();
            g.add(new FieldInsnNode(GETSTATIC, OWNER, "instance", "L" + OWNER + ";"));
            g.add(new JumpInsnNode(IFNONNULL, ok));
            Type ret = Type.getReturnType(mn.desc);
            if (ret.getSort() == Type.BOOLEAN) {
                g.add(new InsnNode(ICONST_0));
                g.add(new InsnNode(IRETURN));
            } else if (ret.getSort() == Type.VOID) {
                g.add(new InsnNode(RETURN));
            } else {
                g.add(new InsnNode(ACONST_NULL));
                g.add(new InsnNode(ARETURN));
            }
            g.add(ok);
            Type[] args = Type.getArgumentTypes(mn.desc);
            Object[] locs = new Object[args.length];
            for (int i = 0; i < args.length; i++) locs[i] = args[i].getInternalName();
            g.add(fNew(locs, new Object[] {}));
            mn.instructions.insert(g);
            clearMethodMeta(mn);
            changed = true;
        }
        return changed;
    }

    // ==================== 5. SuperMartijn642 MagnetItem ====================
    private static boolean patchSmMagnetItem(ClassNode cn) {
        final String OWNER = "com/supermartijn642/simplemagnets/MagnetItem";
        final String STACK = "net/minecraft/world/item/ItemStack";
        final String LEVEL = "net/minecraft/world/level/Level";
        final String ENT = "net/minecraft/world/entity/Entity";
        final String SLOT = "net/minecraft/world/entity/EquipmentSlot";
        final String ITEM_ENT = "net/minecraft/world/entity/item/ItemEntity";
        final String XP = "net/minecraft/world/entity/ExperienceOrb";
        final String PLAYER = "net/minecraft/world/entity/player/Player";
        final String AABB = "net/minecraft/world/phys/AABB";
        final String VEC3 = "net/minecraft/world/phys/Vec3";
        final String LIST = "java/util/List";
        final String ETYPES = "net/minecraft/world/entity/EntityTypes";
        final String ETYPE = "net/minecraft/world/entity/EntityType";
        final String COMMON = "com/supermartijn642/core/CommonUtils";
        final String COMP = "net/minecraft/core/component/DataComponentType";
        final String BOOL = "java/lang/Boolean";

        if (findField(cn, "oalgo$itemPhysicChecked") != null) {
            return false;
        }
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$itemPhysicChecked", "Z", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC, "oalgo$itemPhysicLoaded", "Z", null);

        // Lazy mod-loaded cache (zero <clinit> side effects)
        MethodNode ip = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$isItemPhysicLoaded", "()Z", null, null);
        LabelNode cached = new LabelNode();
        ip.instructions.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$itemPhysicChecked", "Z"));
        ip.instructions.add(new JumpInsnNode(IFNE, cached));
        ip.instructions.add(new LdcInsnNode("itemphysic"));
        ip.instructions.add(new MethodInsnNode(INVOKESTATIC, COMMON, "isModLoaded", "(Ljava/lang/String;)Z", false));
        ip.instructions.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$itemPhysicLoaded", "Z"));
        ip.instructions.add(new InsnNode(ICONST_1));
        ip.instructions.add(new FieldInsnNode(PUTSTATIC, OWNER, "oalgo$itemPhysicChecked", "Z"));
        ip.instructions.add(cached);
        ip.instructions.add(fNew(new Object[] {}, new Object[] {}));
        ip.instructions.add(new FieldInsnNode(GETSTATIC, OWNER, "oalgo$itemPhysicLoaded", "Z"));
        ip.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(ip);

        // Rewrite inventoryUpdate with 2-tick throttle, zero-Vec3 AABB construction, lazy mod check, and indexed loops
        MethodNode mn = requireMethod(cn, "inventoryUpdate",
            "(L" + STACK + ";L" + LEVEL + ";L" + ENT + ";L" + SLOT + ";)V");
        InsnList il = new InsnList();
        LabelNode exit = new LabelNode();
        LabelNode doXp = new LabelNode();
        LabelNode itemLoop = new LabelNode();
        LabelNode itemDone = new LabelNode();
        LabelNode ipLoop = new LabelNode();
        LabelNode xpLoop = new LabelNode();

        // Locals: 0=this, 1=stack, 2=level, 3=entity, 4=slot, 5=range, 6=aabb, 7=list/player, 8=i, 9=n, 10=list2
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(IFNE, exit));
        // 2-tick throttle
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, ENT, "tickCount", "I"));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IAND));
        il.add(new JumpInsnNode(IFNE, exit));
        // ACTIVE component check
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, OWNER, "ACTIVE", "L" + COMP + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STACK, "has", "(L" + COMP + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, exit));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, OWNER, "ACTIVE", "L" + COMP + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, STACK, "get", "(L" + COMP + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, BOOL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, exit));

        // Items
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "canPickupItems", "(L" + STACK + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, doXp));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "getRangeItems", "(L" + STACK + ";)I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        emitBox(il, AABB, ENT);
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, ETYPES, "ITEM", "L" + ETYPE + ";"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 1));
        Handle hPred = new Handle(H_INVOKESPECIAL, OWNER, "lambda$inventoryUpdate$0",
            "(L" + LEVEL + ";L" + ENT + ";L" + STACK + ";L" + ITEM_ENT + ";)Z", false);
        il.add(new InvokeDynamicInsnNode("test",
            "(L" + OWNER + ";L" + LEVEL + ";L" + ENT + ";L" + STACK + ";)Ljava/util/function/Predicate;",
            LMF_BSM,
            Type.getMethodType("(Ljava/lang/Object;)Z"),
            hPred,
            Type.getMethodType("(L" + ITEM_ENT + ";)Z")));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getEntities",
            "(Lnet/minecraft/world/level/entity/EntityTypeTest;L" + AABB + ";Ljava/util/function/Predicate;)L" + LIST + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(itemLoop);
        il.add(fNew(new Object[] {OWNER, STACK, LEVEL, ENT, SLOT, INTEGER, AABB, LIST, INTEGER, INTEGER}, new Object[] {}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IF_ICMPGE, itemDone));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ITEM_ENT));
        il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "lambda$inventoryUpdate$1", "(L" + ENT + ";L" + ITEM_ENT + ";)V", false));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, itemLoop));

        il.add(itemDone);
        il.add(fNew(new Object[] {OWNER, STACK, LEVEL, ENT, SLOT, INTEGER, AABB, LIST, INTEGER, INTEGER}, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(IFNE, doXp));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(INSTANCEOF, PLAYER));
        il.add(new JumpInsnNode(IFEQ, doXp));
        il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$isItemPhysicLoaded", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, doXp));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(ipLoop);
        il.add(fNew(new Object[] {OWNER, STACK, LEVEL, ENT, SLOT, INTEGER, AABB, LIST, INTEGER, INTEGER}, new Object[] {}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IF_ICMPGE, doXp));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ITEM_ENT));
        il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "lambda$inventoryUpdate$2", "(L" + ENT + ";L" + ITEM_ENT + ";)V", false));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, ipLoop));

        // XP
        il.add(doXp);
        il.add(fNew(new Object[] {OWNER, STACK, LEVEL, ENT, SLOT}, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(IFNE, exit));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "canPickupXp", "(L" + STACK + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, exit));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(INSTANCEOF, PLAYER));
        il.add(new JumpInsnNode(IFEQ, exit));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OWNER, "getRangeXp", "(L" + STACK + ";)I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        emitBox(il, AABB, ENT);
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(CHECKCAST, PLAYER));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode(Type.getType("L" + XP + ";")));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)L" + LIST + ";", false));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(xpLoop);
        il.add(fNew(new Object[] {OWNER, STACK, LEVEL, ENT, SLOT, INTEGER, AABB, PLAYER, INTEGER, INTEGER, LIST}, new Object[] {}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IF_ICMPGE, exit));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, XP));
        il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "lambda$inventoryUpdate$3", "(L" + PLAYER + ";L" + XP + ";)V", false));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, xpLoop));

        il.add(exit);
        il.add(fNew(new Object[] {OWNER, STACK, LEVEL, ENT, SLOT}, new Object[] {}));
        il.add(new InsnNode(RETURN));
        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        clearMethodMeta(mn);
        return true;
    }

    private static void emitBox(InsnList il, String aabb, String ent) {
        il.add(new TypeInsnNode(NEW, aabb));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getX", "()D", false));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getY", "()D", false));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getZ", "()D", false));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getX", "()D", false));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getY", "()D", false));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getZ", "()D", false));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new InsnNode(I2D));
        il.add(new InsnNode(DADD));
        il.add(new MethodInsnNode(INVOKESPECIAL, aabb, "<init>", "(DDDDDD)V", false));
    }
}
"""

KIND_BY_JAR = {
    IV_JAR: "iv",
    CC_JAR: "cc",
    IM_JAR: "im",
    SC_JAR: "sc",
    SM_JAR: "sm",
}


def compile_java_patcher(tmp_dir: Path, asm_cp: str) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    src = tmp_dir / "OptSlice10Patcher.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
    res = subprocess.run([javac_bin, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        if res.stdout:
            print(res.stdout, file=sys.stderr)
        if res.stderr:
            print(res.stderr, file=sys.stderr)
        raise RuntimeError(f"javac failed with exit code {res.returncode}")
    return java_bin, f"{tmp_dir}{os.pathsep}{asm_cp}"


def rewrite_jar_with_removals(jar_path: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".slice10.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if fn in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                    seen.add(fn)
                    if is_signature_entry(fn) or fn in removals:
                        continue
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or fn.endswith(".jar"):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_jars(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        if p.is_dir():
            for name in ALL_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
        elif p.is_file() and p.name in KIND_BY_JAR:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(p)
    return found


def process_jar(
    jar_path: Path,
    apply: bool,
    java_bin: str,
    run_cp: str,
    tmp_root: Path,
) -> tuple[int, int]:
    jname = jar_path.name
    kind = KIND_BY_JAR[jname]
    entries = TARGET_CLASSES[jname]
    trim = TRIM_ENTRIES.get(jname, ())

    in_dir = tmp_root / f"{kind}_in"
    out_dir = tmp_root / f"{kind}_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    removals: set[str] = set()
    has_sigs = False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in names:
            if is_signature_entry(n):
                has_sigs = True
        for t in trim:
            if t in names:
                removals.add(t)
        for entry in entries:
            if entry not in names:
                print(f"ERROR: Missing {entry} in {jname}", file=sys.stderr)
                return 0, 1
            dest = in_dir / entry
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(entry))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java_bin, "-cp", run_cp, "OptSlice10Patcher", mode, kind, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        print(f"[{jname}] {res.stdout.strip()}")
    if res.returncode != 0:
        if res.stderr:
            print(f"[{jname}] ERROR: {res.stderr.strip()}", file=sys.stderr)
        return 0, 1

    pending = 0
    for line in res.stdout.splitlines():
        if line.startswith("RESULT pending="):
            pending = int(line.split("pending=")[1].split()[0])
    pending += len(removals)

    if not apply:
        for r in sorted(removals):
            print(f"[{jname}] PENDING_TRIM: {r}")
        if has_sigs:
            print(f"[{jname}] PENDING_SIG_STRIP")
            pending += 1
        return pending, 0

    if pending == 0 and not has_sigs:
        print(f"[{jname}] ALREADY_APPLIED (sha256={sha256_file(jar_path)[:12]})")
        return 0, 0

    replacements: dict[str, bytes] = {}
    for entry in entries:
        out_file = out_dir / entry
        if out_file.is_file():
            replacements[entry] = out_file.read_bytes()

    before = jar_path.stat().st_size
    rewrite_jar_with_removals(jar_path, replacements, removals)
    after = jar_path.stat().st_size
    print(
        f"[{jname}] APPLIED ({len(replacements)} classes, {len(removals)} trimmed, "
        f"{before} -> {after} bytes, sha256={sha256_file(jar_path)[:12]})"
    )
    return 0, 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Slice 10 optimizer & bug-fix patcher (IV, CC-Suite, Immersive-Suite, SecurityCraft, SM642)."
    )
    parser.add_argument("--mods", type=Path, help="Directory containing target mod JARs.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="*", metavar="PATH", help="Check target JARs (exit 1 if pending).")
    mode.add_argument("--apply", nargs="*", metavar="PATH", help="Apply patches in place (idempotent).")
    parser.add_argument("--asm-dir", help="Optional OW2 ASM 9.x directory.")
    args = parser.parse_args()

    apply = args.apply is not None
    raw_paths: list[Path] = []
    if args.mods:
        raw_paths.append(args.mods)
    extra = args.apply if apply else args.check
    if extra:
        raw_paths.extend(Path(x) for x in extra)
    if not raw_paths:
        print("ERROR: Specify --mods <dir> or pass JAR/directory path(s).", file=sys.stderr)
        return 2

    jars = collect_jars(raw_paths)
    if not jars:
        print("ERROR: No Slice 10 target JARs found.", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    total_pending = 0
    errors = 0
    with tempfile.TemporaryDirectory(prefix="opt_slice10_") as td:
        tmp_root = Path(td)
        java_bin, run_cp = compile_java_patcher(tmp_root, asm_cp)
        for jp in jars:
            pend, err = process_jar(jp, apply, java_bin, run_cp, tmp_root)
            total_pending += pend
            errors += err

    if errors:
        print(f"FAILED: {errors} error(s).", file=sys.stderr)
        return 2
    if not apply and total_pending > 0:
        print(f"CHECK: {total_pending} pending change(s) across {len(jars)} jar(s).")
        return 1
    print(f"OK: {len(jars)} jar(s) {'patched' if apply else 'up to date'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
