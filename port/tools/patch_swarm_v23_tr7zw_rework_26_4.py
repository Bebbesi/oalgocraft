#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for TR7ZW-Suite-26.4.jar (Slice 8 rework).

Preserves prior p2t patch (SkinTextureLoader.loadSkin null guards).

Fixes and optimizations:
1. dev/tr7zw/entityculling/EntityCullingModBase:
   - extractEntityData: in the 17x17 (289-chunk) loop, hoists ClientLevel, ClientChunkCache,
     player chunkX, and player chunkZ outside the loops (previously called player.chunkPosition()
     578 times per pass!), uses non-loading ClientChunkCache.getChunk(cx, cz, false) with null
     check instead of chunk-loading ClientLevel.getChunk(cx, cz), and skips chunks whose
     getBlockEntities() map is empty.
2. dev/tr7zw/entityculling/util/ECUtil:
   - resolveSection: replaces chunk-loading ClientLevel.getChunk(cx, cz) with non-loading
     ClientChunkCache.getChunk(cx, cz, false) + null guard.
3. dev/tr7zw/entityculling/CullTask:
   - run(): adds 50ms backoff sleep inside the catch(Exception) block so sleepDelay==0
     cannot busy-spin printing stack traces indefinitely on recurring errors.
4. dev/tr7zw/notenoughanimations/animations/fullbody/FreezingAnimation:
   - isValid: replaces level.getBlockStatesIfLoaded(bb.deflate(1e-6)).anyMatch(...)
     (allocates Stream + Spliterator + Predicate every frame per rendered player) with a
     zero-alloc MutableBlockPos loop over intersecting loaded chunks/blocks checking
     POWDER_SNOW / POWDER_SNOW_CAULDRON.
5. dev/tr7zw/notenoughanimations/animations/fullbody/LadderAnimation:
   - isValid: hoists GeneralUtil.getWorld().getBlockState(lastClimbablePos.get()).getBlock().getClass()
     out of the ladderLikeBlocks loop (previously looked up world + Optional.get() + BlockState
     on every candidate class!).
6. dev/tr7zw/skinlayers/render/CustomizableModelPart:
   - Adds reusable per-instance scratch fields (Matrix4f oalgo$rotMat, Vector3f oalgo$normal)
     eliminating per-part Matrix4f allocation in translateAndRotate() and per-polygon
     Vector3f allocation in compile() on every frame.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\TR7ZW-Suite-26.4.jar")
MARKER_ENTRY = "META-INF/oalgo-v23-tr7zw-rework-26.4.marker"
MARKER_VALUE = b"v23-tr7zw-rework-1\n"

TARGETS = (
    "dev/tr7zw/entityculling/EntityCullingModBase.class",
    "dev/tr7zw/entityculling/util/ECUtil.class",
    "dev/tr7zw/entityculling/CullTask.class",
    "dev/tr7zw/notenoughanimations/animations/fullbody/FreezingAnimation.class",
    "dev/tr7zw/notenoughanimations/animations/fullbody/LadderAnimation.class",
    "dev/tr7zw/skinlayers/render/CustomizableModelPart.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchTR7ZWRework {
    static final String ECMB = "dev/tr7zw/entityculling/EntityCullingModBase";
    static final String ECU = "dev/tr7zw/entityculling/util/ECUtil";
    static final String CT = "dev/tr7zw/entityculling/CullTask";
    static final String FA = "dev/tr7zw/notenoughanimations/animations/fullbody/FreezingAnimation";
    static final String LA = "dev/tr7zw/notenoughanimations/animations/fullbody/LadderAnimation";
    static final String CMP = "dev/tr7zw/skinlayers/render/CustomizableModelPart";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String CL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String CCC = "net/minecraft/client/multiplayer/ClientChunkCache";
    static final String LP = "net/minecraft/client/player/LocalPlayer";
    static final String ACP = "net/minecraft/client/player/AbstractClientPlayer";
    static final String CP = "net/minecraft/world/level/ChunkPos";
    static final String LC = "net/minecraft/world/level/chunk/LevelChunk";
    static final String LVL = "net/minecraft/world/level/Level";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String MBP = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String GU = "dev/tr7zw/transition/mc/GeneralUtil";
    static final String M4 = "org/joml/Matrix4f";
    static final String V3 = "org/joml/Vector3f";
    static final String PD = "dev/tr7zw/notenoughanimations/access/PlayerData";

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

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    // 1. EntityCullingModBase.extractEntityData: hoist chunkX/chunkZ/level/chunkSource, non-loading getChunk(,,false), skip empty BE maps
    static boolean patchEntityCullingModBase(ClassNode cn) {
        if (hasMethod(cn, "oalgo$extractBlockEntities", "(L" + MC + ";Ljava/util/List;)V")) return false;
        // Add clean helper method oalgo$extractBlockEntities(Minecraft mc, List out)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$extractBlockEntities", "(L" + MC + ";Ljava/util/List;)V", null, null);
        InsnList il = new InsnList();
        // locals: 0=this, 1=mc, 2=out, 3=level, 4=cs, 5=pcx, 6=pcz, 7=dx, 8=dz, 9=chunk, 10=beMap
        LabelNode ret = new LabelNode();
        LabelNode outerLoop = new LabelNode();
        LabelNode innerLoop = new LabelNode();
        LabelNode nextInner = new LabelNode();
        LabelNode nextOuter = new LabelNode();
        Object[] fOuter = new Object[]{ECMB, MC, "java/util/List", CL, CCC, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fInner = new Object[]{ECMB, MC, "java/util/List", CL, CCC, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CL + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LP + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CL, "getChunkSource", "()L" + CCC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LP, "chunkPosition", "()L" + CP + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(outerLoop);
        il.add(new FrameNode(Opcodes.F_NEW, fOuter.length, fOuter, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, ret));

        il.add(new IntInsnNode(Opcodes.BIPUSH, -8));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(innerLoop);
        il.add(new FrameNode(Opcodes.F_NEW, fInner.length, fInner, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, nextOuter));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCC, "getChunk", "(IIZ)L" + LC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nextInner));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LC, "getBlockEntities", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextInner));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ECMB, "prefetchBlockEntityData", "(Ljava/util/List;Ljava/util/Map;)V", false));

        il.add(nextInner);
        il.add(new FrameNode(Opcodes.F_NEW, fInner.length, fInner, 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, innerLoop));

        il.add(nextOuter);
        il.add(new FrameNode(Opcodes.F_NEW, fOuter.length, fOuter, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, outerLoop));

        il.add(ret);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ECMB, MC, "java/util/List"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        h.instructions = il;
        cn.methods.add(h);

        // Replace BIPUSH -8 .. ISTORE 3 .. outer loop .. IINC 3, 1; GOTO outer with call to oalgo$extractBlockEntities
        MethodNode eed = findMethod(cn, "extractEntityData", "(L" + MC + ";)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = eed.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode && n.getOpcode() == Opcodes.BIPUSH && ((IntInsnNode) n).operand == -8) {
                start = n;
            } else if (start != null && n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("prefetchBlockEntityData")) {
                // Scan forward to the outer loop backedge GOTO
                int gotos = 0;
                for (AbstractInsnNode s = n.getNext(); s != null; s = s.getNext()) {
                    if (s.getOpcode() == Opcodes.GOTO) {
                        gotos++;
                        if (gotos == 2) {
                            end = s;
                            break;
                        }
                    }
                }
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("Could not locate 17x17 loop in extractEntityData");
        // Keep everything after end; replace [start..end] with ALOAD 0; ALOAD 1; ALOAD 2; INVOKEVIRTUAL oalgo$extractBlockEntities
        AbstractInsnNode cur = start;
        while (cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            eed.instructions.remove(cur);
            cur = nxt;
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ECMB, "oalgo$extractBlockEntities", "(L" + MC + ";Ljava/util/List;)V", false));
        eed.instructions.insertBefore(end, call);
        eed.instructions.remove(end);
        // Clean dead FrameNodes that might reference old loop locals? Actually BasicVerifier & CheckClassAdapter verify all frames immediately!
        return true;
    }

    // 2. ECUtil.resolveSection: non-loading getChunk(cx, cz, false) + null guard
    static boolean patchECUtil(ClassNode cn) {
        MethodNode mn = findMethod(cn, "resolveSection", "(L" + CL + ";III)Ldev/tr7zw/entityculling/access/ChunkSectionAccess;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals(CL) && ((MethodInsnNode) n).name.equals("getChunk")) {
                InsnList repl = new InsnList();
                // Stack before: level, cx, cz
                // Store cz, cx, call level.getChunkSource().getChunk(cx, cz, false)
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ECU, "oalgo$getChunkNow", "(L" + CL + ";II)L" + LC + ";", false));
                mn.instructions.insertBefore(n, repl);
                mn.instructions.remove(n);

                // Add null check right after ASTORE 4
                AbstractInsnNode st = mn.instructions.getFirst();
                while (st != null && !(st instanceof VarInsnNode && st.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) st).var == 4)) {
                    st = st.getNext();
                }
                if (st == null) throw new IllegalStateException("ECUtil.resolveSection missing ASTORE 4");
                // Add helper oalgo$getChunkNow
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getChunkNow", "(L" + CL + ";II)L" + LC + ";", null, null);
                InsnList hil = new InsnList();
                hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CL, "getChunkSource", "()L" + CCC + ";", false));
                hil.add(new VarInsnNode(Opcodes.ILOAD, 1));
                hil.add(new VarInsnNode(Opcodes.ILOAD, 2));
                hil.add(new InsnNode(Opcodes.ICONST_0));
                hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCC, "getChunk", "(IIZ)L" + LC + ";", false));
                hil.add(new InsnNode(Opcodes.ARETURN));
                h.instructions = hil;
                cn.methods.add(h);

                // Insert null check right after the label where chunk is used (after try/catch handler)
                for (AbstractInsnNode s = mn.instructions.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof MethodInsnNode && ((MethodInsnNode) s).owner.equals(CL) && ((MethodInsnNode) s).name.equals("getSectionIndexFromSectionY")) {
                        AbstractInsnNode a0 = s.getPrevious();
                        while (a0 != null && !(a0 instanceof VarInsnNode && a0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) a0).var == 0)) {
                            a0 = a0.getPrevious();
                        }
                        if (a0 != null) {
                            LabelNode nonNull = new LabelNode();
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                            guard.add(new InsnNode(Opcodes.ACONST_NULL));
                            guard.add(new InsnNode(Opcodes.ARETURN));
                            guard.add(nonNull);
                            guard.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{CL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LC}, 0, new Object[]{}));
                            mn.instructions.insertBefore(a0, guard);
                        }
                        break;
                    }
                }
                return true;
            }
        }
        return false;
    }

    // 3. CullTask.run(): add 50ms backoff inside catch(Exception) so sleepDelay==0 never spins
    static boolean patchCullTask(ClassNode cn) {
        MethodNode mn = findMethod(cn, "run", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/lang/Exception") && ((MethodInsnNode) n).name.equals("printStackTrace")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode && ((MethodInsnNode) nxt).name.equals("oalgo$backoff")) return false;
                if (!hasMethod(cn, "oalgo$backoff", "()V")) {
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$backoff", "()V", null, null);
                    InsnList il = new InsnList();
                    LabelNode ts = new LabelNode(), te = new LabelNode(), tc = new LabelNode(), done = new LabelNode();
                    il.add(ts);
                    il.add(new LdcInsnNode(50L));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
                    il.add(te);
                    il.add(new JumpInsnNode(Opcodes.GOTO, done));
                    il.add(tc);
                    il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/InterruptedException"}));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
                    il.add(done);
                    il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
                    il.add(new InsnNode(Opcodes.RETURN));
                    h.instructions = il;
                    h.tryCatchBlocks.add(new TryCatchBlockNode(ts, te, tc, "java/lang/InterruptedException"));
                    cn.methods.add(h);
                }
                mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, CT, "oalgo$backoff", "()V", false));
                return true;
            }
        }
        return false;
    }

    // 4. FreezingAnimation.isValid: zero-alloc MutableBlockPos loop instead of getBlockStatesIfLoaded().anyMatch()
    static boolean patchFreezingAnimation(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isValid", "(L" + ACP + ";L" + PD + ";)Z");
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("getBlockStatesIfLoaded")) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) return false;

        InsnList il = new InsnList();
        // locals: 0=this, 1=player, 2=data, 3=level, 4=bb, 5=minX, 6=minY, 7=minZ, 8=maxX, 9=maxY, 10=maxZ, 11=pos, 12=x, 13=y, 14=z, 15=state
        LabelNode retFalse = new LabelNode();
        LabelNode xLoop = new LabelNode(), yLoop = new LabelNode(), zLoop = new LabelNode();
        LabelNode xNext = new LabelNode(), yNext = new LabelNode(), zNext = new LabelNode();
        LabelNode retTrue = new LabelNode();
        Object[] fX = new Object[]{FA, ACP, PD, LVL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBP, Opcodes.INTEGER};
        Object[] fY = new Object[]{FA, ACP, PD, LVL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBP, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] fZ = new Object[]{FA, ACP, PD, LVL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACP, "canFreeze", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GU, "getWorld", "()L" + LVL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACP, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Compute deflated coords directly without allocating a deflated AABB!
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D"));
        il.add(new LdcInsnNode(1.0E-6d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
        il.add(new LdcInsnNode(1.0E-6d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D"));
        il.add(new LdcInsnNode(1.0E-6d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D"));
        il.add(new LdcInsnNode(1.0E-6d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D"));
        il.add(new LdcInsnNode(1.0E-6d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D"));
        il.add(new LdcInsnNode(1.0E-6d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // Only allocate MutableBlockPos if region is loaded
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "hasChunksAt", "(IIIIII)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

        il.add(new TypeInsnNode(Opcodes.NEW, MBP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBP, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(xLoop);
        il.add(new FrameNode(Opcodes.F_NEW, fX.length, fX, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, retFalse));

        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(yLoop);
        il.add(new FrameNode(Opcodes.F_NEW, fY.length, fY, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, xNext));

        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(zLoop);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, yNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBP, "set", "(III)L" + MBP + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "POWDER_SNOW", "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "POWDER_SNOW_CAULDRON", "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));

        il.add(zNext);
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, zLoop));

        il.add(yNext);
        il.add(new FrameNode(Opcodes.F_NEW, fY.length, fY, 0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, yLoop));

        il.add(xNext);
        il.add(new FrameNode(Opcodes.F_NEW, fX.length, fX, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, xLoop));

        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FA, ACP, PD}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return true;
    }

    // 5. LadderAnimation.isValid: hoist world/pos/block.getClass() outside loop
    static boolean patchLadderAnimation(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isValid", "(L" + ACP + ";L" + PD + ";)Z");
        boolean hasWorldInLoop = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals(GU) && ((MethodInsnNode) n).name.equals("getWorld")) {
                hasWorldInLoop = true;
                break;
            }
        }
        if (!hasWorldInLoop) return false;
        // Check if already hoisted (getWorld appears before iterator())
        int wi = -1, ii = -1, idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals(GU) && ((MethodInsnNode) n).name.equals("getWorld")) wi = idx;
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("iterator")) ii = idx;
        }
        if (wi >= 0 && ii >= 0 && wi < ii) return false;

        InsnList il = new InsnList();
        LabelNode retFalse = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        // locals: 0=this, 1=player, 2=data, 3=opt, 4=lvl, 5=blockCls, 6=it, 7=c
        Object[] f = new Object[]{LA, ACP, PD, "java/util/Optional", LVL, "java/lang/Class", "java/util/Iterator"};
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACP, "onClimbable", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/tr7zw/notenoughanimations/util/NMSWrapper", "onGround", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACP, "getLastClimbablePos", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GU, "getWorld", "()L" + LVL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LA, "ladderLikeBlocks", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Class"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom", "(Ljava/lang/Class;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LA, ACP, PD}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return true;
    }

    // 6. CustomizableModelPart: reuse scratch Matrix4f and Vector3f
    static boolean patchCustomizableModelPart(ClassNode cn) {
        boolean changed = false;
        if (!hasField(cn, "oalgo$rotMat")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$rotMat", "L" + M4 + ";", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$normal", "L" + V3 + ";", null, null));
            for (MethodNode mn : cn.methods) {
                if (mn.name.equals("<init>")) {
                    AbstractInsnNode ret = mn.instructions.getLast();
                    while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                    if (ret != null) {
                        InsnList init = new InsnList();
                        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        init.add(new TypeInsnNode(Opcodes.NEW, M4));
                        init.add(new InsnNode(Opcodes.DUP));
                        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, M4, "<init>", "()V", false));
                        init.add(new FieldInsnNode(Opcodes.PUTFIELD, CMP, "oalgo$rotMat", "L" + M4 + ";"));
                        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        init.add(new TypeInsnNode(Opcodes.NEW, V3));
                        init.add(new InsnNode(Opcodes.DUP));
                        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, V3, "<init>", "()V", false));
                        init.add(new FieldInsnNode(Opcodes.PUTFIELD, CMP, "oalgo$normal", "L" + V3 + ";"));
                        mn.instructions.insertBefore(ret, init);
                    }
                }
            }
            changed = true;
        }

        MethodNode tar = findMethod(cn, "translateAndRotate", "(Lcom/mojang/blaze3d/vertex/PoseStack;)V");
        for (AbstractInsnNode n = tar.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.NEW && ((TypeInsnNode) n).desc.equals(M4)) {
                AbstractInsnNode dup = nextReal(n);
                AbstractInsnNode init = (dup != null) ? nextReal(dup) : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP && init instanceof MethodInsnNode && ((MethodInsnNode) init).owner.equals(M4) && ((MethodInsnNode) init).name.equals("<init>")) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new FieldInsnNode(Opcodes.GETFIELD, CMP, "oalgo$rotMat", "L" + M4 + ";"));
                    tar.instructions.insertBefore(n, repl);
                    tar.instructions.remove(n);
                    tar.instructions.remove(dup);
                    tar.instructions.remove(init);
                    changed = true;
                    break;
                }
            }
        }

        MethodNode cmp = findMethod(cn, "compile", "(Lnet/minecraft/client/model/geom/ModelPart;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;III)V");
        for (AbstractInsnNode n = cmp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.NEW && ((TypeInsnNode) n).desc.equals(V3)) {
                AbstractInsnNode dup = nextReal(n);
                if (dup != null && dup.getOpcode() == Opcodes.DUP) {
                    // Find matching INVOKESPECIAL Vector3f.<init>(FFF)V
                    AbstractInsnNode init = null;
                    for (AbstractInsnNode s = dup.getNext(); s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode && ((MethodInsnNode) s).owner.equals(V3) && ((MethodInsnNode) s).name.equals("<init>")) {
                            init = s;
                            break;
                        }
                    }
                    if (init != null && ((MethodInsnNode) init).desc.equals("(FFF)V")) {
                        InsnList pre = new InsnList();
                        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        pre.add(new FieldInsnNode(Opcodes.GETFIELD, CMP, "oalgo$normal", "L" + V3 + ";"));
                        cmp.instructions.insertBefore(n, pre);
                        cmp.instructions.remove(n);
                        cmp.instructions.remove(dup);
                        cmp.instructions.insertBefore(init, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3, "set", "(FFF)L" + V3 + ";", false));
                        cmp.instructions.remove(init);
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = args[0].equals("--apply");
        Path dir = Paths.get(args[1]);
        boolean anyChanged = false;
        String[] files = {
            "dev/tr7zw/entityculling/EntityCullingModBase.class",
            "dev/tr7zw/entityculling/util/ECUtil.class",
            "dev/tr7zw/entityculling/CullTask.class",
            "dev/tr7zw/notenoughanimations/animations/fullbody/FreezingAnimation.class",
            "dev/tr7zw/notenoughanimations/animations/fullbody/LadderAnimation.class",
            "dev/tr7zw/skinlayers/render/CustomizableModelPart.class"
        };
        for (String rel : files) {
            Path p = dir.resolve(rel);
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean ch;
            switch (rel) {
                case "dev/tr7zw/entityculling/EntityCullingModBase.class": ch = patchEntityCullingModBase(cn); break;
                case "dev/tr7zw/entityculling/util/ECUtil.class": ch = patchECUtil(cn); break;
                case "dev/tr7zw/entityculling/CullTask.class": ch = patchCullTask(cn); break;
                case "dev/tr7zw/notenoughanimations/animations/fullbody/FreezingAnimation.class": ch = patchFreezingAnimation(cn); break;
                case "dev/tr7zw/notenoughanimations/animations/fullbody/LadderAnimation.class": ch = patchLadderAnimation(cn); break;
                case "dev/tr7zw/skinlayers/render/CustomizableModelPart.class": ch = patchCustomizableModelPart(cn); break;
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
    with tempfile.TemporaryDirectory(prefix="oalgo_tr7zw_rework_") as td:
        tdir = Path(td)
        src = tdir / "PatchTR7ZWRework.java"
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
        proc = subprocess.run([java, "-cp", cp, "PatchTR7ZWRework", mode, str(classes_dir)], capture_output=True, text=True)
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
    with tempfile.TemporaryDirectory(prefix="oalgo_tr7zw_st_") as td:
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
