#!/usr/bin/env python3
"""Ensure canonical vanilla dimensions deterministically win in Biolith (Quark-Suite-26.4.jar).

Root cause:
  In com.terraformersmc.biolith.impl.biome.BiomeCoordinator.handleWorldStarting(ServerLevel),
  Biolith binds END_STATE / NETHER_STATE / OVERWORLD_STATE to whichever ServerLevel with
  BuiltinDimensionTypes.END / NETHER / OVERWORLD starts first, and ignores all subsequent
  worlds of that dimension type ("cowardly ignoring '<dim>' in favor of '<existing>'").

  Because LevelStem creation order for non-overworld dimensions is non-deterministic,
  mock/auxiliary dimensions sharing a vanilla DimensionType (such as
  quantum_quarry:end_dimension_mock or quantum_quarry:nether_dimension_mock) can start
  before minecraft:the_end / minecraft:the_nether (~50% of boots), causing Biolith to
  bind END_STATE and EndBiomePlacement.world to the mock world and ignore minecraft:the_end.

Fix:
  1. BiomeCoordinator.handleWorldStarting(ServerLevel):
     Replace the raw `STATE == null` guards for END, NETHER, and OVERWORLD with a helper
     `oalgo$shouldBindWorld(existingState, world, canonicalLevel, promoteMsg)` that:
       - binds normally when existingState == null (preserving provisional init so early
         structure/biome queries on mock worlds never NPE before the canonical level starts,
         and preserving full fallback when a custom pack omits vanilla dimensions),
       - deterministically promotes/rebinds when existingState is non-canonical and the
         incoming world IS the canonical vanilla dimension (Level.END, Level.NETHER,
         Level.OVERWORLD),
       - ignores duplicates once the canonical dimension is bound.
  2. DimensionBiomePlacement$ReplacementRequestSet:
     Allow re-finalizing cleanly on canonical dimension promotion without throwing
     IllegalStateException or mutating `this.requests` in place:
       - snapshot the pre-finalization registration list in `oalgo$baseRequests`,
       - run `oalgo$completeWork(biomeEntryGetter, new ArrayList<>(base))` on a local
         mutable copy and atomically publish `this.requests = List.copyOf(work)` (so
         concurrent background workers reading `this.requests` never observe mutation
         and fresh-world shuffle order is identical regardless of dimension load order),
       - restore and clear `oalgo$baseRequests` in `reopen()`.
  3. DimensionBiomePlacement$SubBiomeRequestSet:
     Allow idempotent re-finalization in `complete(HolderGetter)` (already builds a new
     deterministically sorted immutable List via Stream.toList() and assigns atomically).

Usage:
  python port/tools/patch_biolith_end_race_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_biolith_end_race_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_biolith_end_race_26_4.py --self-test <jar_or_mods_dir> [--asm-dir DIR]

Exit codes:
  --check:     0 already patched, 1 unpatched, 2 invalid jar or unexpected bytecode
  --apply:     0 patched or already patched, 2 error
  --self-test: 0 all checks and JVM unit tests passed, 1 failure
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
    write_zip_entry,
)

JAR_NAME = "Quark-Suite-26.4.jar"
COORD_CLASS = "com/terraformersmc/biolith/impl/biome/BiomeCoordinator.class"
RRS_CLASS = "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$ReplacementRequestSet.class"
SBRS_CLASS = "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$SubBiomeRequestSet.class"
TARGET_CLASSES = (COORD_CLASS, RRS_CLASS, SBRS_CLASS)

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchBiolithEndRace {
    static final String COORD = "com/terraformersmc/biolith/impl/biome/BiomeCoordinator";
    static final String RRS = "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$ReplacementRequestSet";
    static final String SBRS = "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$SubBiomeRequestSet";
    static final String BIOLITH = "com/terraformersmc/biolith/impl/Biolith";
    static final String STATE = "com/terraformersmc/biolith/impl/config/BiolithState";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String HOLDER_GETTER = "net/minecraft/core/HolderGetter";
    static final String LOGGER = "org/slf4j/Logger";

    static final String SHOULD_BIND_NAME = "oalgo$shouldBindWorld";
    static final String SHOULD_BIND_DESC =
        "(L" + STATE + ";L" + SERVER_LEVEL + ";L" + RESOURCE_KEY + ";Ljava/lang/String;)Z";
    static final String BASE_REQUESTS_FIELD = "oalgo$baseRequests";
    static final String COMPLETE_WORK_NAME = "oalgo$completeWork";
    static final String COMPLETE_WORK_DESC = "(L" + HOLDER_GETTER + ";Ljava/util/List;)V";
    static final String TAKE_BASE_NAME = "oalgo$takeBaseOrRequests";
    static final String TAKE_BASE_DESC = "()Ljava/util/List;";

    static boolean isRealInsn(AbstractInsnNode n) {
        int t = n.getType();
        return t != AbstractInsnNode.LABEL
            && t != AbstractInsnNode.LINE
            && t != AbstractInsnNode.FRAME;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && !isRealInsn(cur)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (isRealInsn(n)) {
                out.add(n);
            }
        }
        return out;
    }

    static MethodNode findUniqueMethod(ClassNode cn, String name, String desc) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                if (found != null) {
                    throw new IllegalStateException("Duplicate method " + cn.name + "." + name + desc);
                }
                found = m;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return found;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    static byte[] emitAndVerify(ClassReader origCr, ClassNode cn) throws Exception {
        checkUniqueMembers(cn);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        ClassReader verifyCr = new ClassReader(out);
        verifyCr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode verifyCn = new ClassNode(Opcodes.ASM9);
        verifyCr.accept(verifyCn, 0);
        checkUniqueMembers(verifyCn);
        for (MethodNode m : verifyCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(verifyCn.name, m);
        }
        return out;
    }

    // =========================================================================
    // 1. BiomeCoordinator
    // =========================================================================

    static int countShouldBindCalls(MethodNode m) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(COORD)
                    && mi.name.equals(SHOULD_BIND_NAME)
                    && mi.desc.equals(SHOULD_BIND_DESC)) {
                count++;
            }
        }
        return count;
    }

    static boolean isCoordPatched(ClassNode cn) {
        if (!hasMethod(cn, SHOULD_BIND_NAME, SHOULD_BIND_DESC)) {
            return false;
        }
        MethodNode m = findUniqueMethod(cn, "handleWorldStarting", "(L" + SERVER_LEVEL + ";)V");
        return countShouldBindCalls(m) == 3;
    }

    static MethodNode buildShouldBindMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SHOULD_BIND_NAME,
            SHOULD_BIND_DESC,
            null,
            null
        );
        LabelNode lNonnull = new LabelNode();
        LabelNode lIsCanonical = new LabelNode();
        LabelNode lPromote = new LabelNode();

        // if (existingState == null) return true;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonnull));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        // if (!canonicalLevel.equals(world.dimension())) return false;
        m.instructions.add(lNonnull);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "dimension", "()L" + RESOURCE_KEY + ";", false
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lIsCanonical));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Identifier existingId = existingState.getWorldId();
        // if (canonicalLevel.identifier().equals(existingId)) return false;
        m.instructions.add(lIsCanonical);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, STATE, "getWorldId", "()L" + IDENTIFIER + ";", false
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, RESOURCE_KEY, "identifier", "()L" + IDENTIFIER + ";", false
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPromote));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Biolith.LOGGER.info(promoteMsg, world.dimension().identifier(), existingId);
        // return true;
        m.instructions.add(lPromote);
        m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{IDENTIFIER}, 0, null));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BIOLITH, "LOGGER", "L" + LOGGER + ";"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "dimension", "()L" + RESOURCE_KEY + ";", false
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, RESOURCE_KEY, "identifier", "()L" + IDENTIFIER + ";", false
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, LOGGER, "info", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true
        ));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static byte[] patchCoordinator(byte[] raw) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!COORD.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (isCoordPatched(cn)) {
            return null;
        }
        if (hasMethod(cn, SHOULD_BIND_NAME, SHOULD_BIND_DESC)) {
            throw new IllegalStateException("Partial patch detected in BiomeCoordinator");
        }

        MethodNode m = findUniqueMethod(cn, "handleWorldStarting", "(L" + SERVER_LEVEL + ";)V");
        int patchedEnd = 0;
        int patchedNether = 0;
        int patchedOverworld = 0;

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(COORD)
                    && fi.desc.equals("L" + STATE + ";")) {
                AbstractInsnNode nr = nextReal(fi);
                if (nr instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    String levelField;
                    String promoteMsg;
                    if ("END_STATE".equals(fi.name)) {
                        levelField = "END";
                        promoteMsg = "Promoting canonical End dimension '{}' over provisional '{}'";
                        patchedEnd++;
                    } else if ("NETHER_STATE".equals(fi.name)) {
                        levelField = "NETHER";
                        promoteMsg = "Promoting canonical Nether dimension '{}' over provisional '{}'";
                        patchedNether++;
                    } else if ("OVERWORLD_STATE".equals(fi.name)) {
                        levelField = "OVERWORLD";
                        promoteMsg = "Promoting canonical Overworld dimension '{}' over provisional '{}'";
                        patchedOverworld++;
                    } else {
                        n = next;
                        continue;
                    }

                    InsnList inject = new InsnList();
                    inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    inject.add(new FieldInsnNode(
                        Opcodes.GETSTATIC, LEVEL, levelField, "L" + RESOURCE_KEY + ";"
                    ));
                    inject.add(new LdcInsnNode(promoteMsg));
                    inject.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, COORD, SHOULD_BIND_NAME, SHOULD_BIND_DESC, false
                    ));
                    m.instructions.insert(fi, inject);
                    ji.setOpcode(Opcodes.IFEQ);
                    next = ji.getNext();
                }
            }
            n = next;
        }

        if (patchedEnd != 1 || patchedNether != 1 || patchedOverworld != 1) {
            throw new IllegalStateException(
                "Unexpected BiomeCoordinator.handleWorldStarting shape: end="
                    + patchedEnd + " nether=" + patchedNether + " overworld=" + patchedOverworld
            );
        }

        cn.methods.add(buildShouldBindMethod());
        byte[] out = emitAndVerify(cr, cn);

        ClassNode post = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(post, 0);
        if (!isCoordPatched(post)) {
            throw new IllegalStateException("Post-patch check failed for BiomeCoordinator");
        }
        return out;
    }

    // =========================================================================
    // 2. DimensionBiomePlacement$ReplacementRequestSet
    // =========================================================================

    static boolean isRrsPatched(ClassNode cn) {
        return hasField(cn, BASE_REQUESTS_FIELD, "Ljava/util/List;")
            && hasMethod(cn, COMPLETE_WORK_NAME, COMPLETE_WORK_DESC)
            && hasMethod(cn, TAKE_BASE_NAME, TAKE_BASE_DESC);
    }

    static MethodNode buildRrsCompleteWrapper(int access, String signature) {
        MethodNode m = new MethodNode(access, "complete", "(L" + HOLDER_GETTER + ";)V", signature, null);
        LabelNode lSnapshot = new LabelNode();
        LabelNode lCall = new LabelNode();

        // List base;
        // if (this.finalized && (base = this.oalgo$baseRequests) != null) goto lCall;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RRS, "finalized", "Z"));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSnapshot));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RRS, BASE_REQUESTS_FIELD, "Ljava/util/List;"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lCall));

        // lSnapshot:
        // base = List.copyOf(this.requests);
        // this.oalgo$baseRequests = base;
        m.instructions.add(lSnapshot);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RRS, "requests", "Ljava/util/List;"));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true
        ));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.SWAP));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, RRS, BASE_REQUESTS_FIELD, "Ljava/util/List;"));

        // lCall:
        // this.oalgo$completeWork(biomeEntryGetter, new ArrayList<>(base));
        m.instructions.add(lCall);
        m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, RRS, COMPLETE_WORK_NAME, COMPLETE_WORK_DESC, false
        ));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static MethodNode buildRrsTakeBaseMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            TAKE_BASE_NAME,
            TAKE_BASE_DESC,
            null,
            null
        );
        LabelNode lFallback = new LabelNode();

        // List base = this.oalgo$baseRequests;
        // this.oalgo$baseRequests = null;
        // if (base != null) return base;
        // return this.requests;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RRS, BASE_REQUESTS_FIELD, "Ljava/util/List;"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, RRS, BASE_REQUESTS_FIELD, "Ljava/util/List;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));

        m.instructions.add(lFallback);
        m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RRS, "requests", "Ljava/util/List;"));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static void removeFinalizedThrowGuard(MethodNode m, String owner) {
        List<AbstractInsnNode> seq = realInsns(m.instructions);
        int guardIdx = -1;
        for (int i = 0; i + 7 < seq.size(); i++) {
            AbstractInsnNode a0 = seq.get(i);
            AbstractInsnNode a1 = seq.get(i + 1);
            AbstractInsnNode a2 = seq.get(i + 2);
            AbstractInsnNode a3 = seq.get(i + 3);
            AbstractInsnNode a4 = seq.get(i + 4);
            AbstractInsnNode a5 = seq.get(i + 5);
            AbstractInsnNode a6 = seq.get(i + 6);
            AbstractInsnNode a7 = seq.get(i + 7);
            if (a0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                    && a1 instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD
                    && f.owner.equals(owner) && f.name.equals("finalized") && f.desc.equals("Z")
                    && a2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ
                    && a3 instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW
                    && t.desc.equals("java/lang/IllegalStateException")
                    && a4.getOpcode() == Opcodes.DUP
                    && a5 instanceof LdcInsnNode
                    && a6 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && mi.owner.equals("java/lang/IllegalStateException")
                    && a7.getOpcode() == Opcodes.ATHROW) {
                guardIdx = i;
                break;
            }
        }
        if (guardIdx < 0) {
            throw new IllegalStateException("Missing finalized throw guard in " + owner + "." + m.name);
        }

        AbstractInsnNode first = seq.get(guardIdx);
        JumpInsnNode jump = (JumpInsnNode) seq.get(guardIdx + 2);
        AbstractInsnNode last = seq.get(guardIdx + 7);
        LabelNode targetLabel = jump.label;

        // Verify no other jump targets targetLabel.
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n != jump && n instanceof JumpInsnNode other && other.label == targetLabel) {
                throw new IllegalStateException("Unexpected second jump to guard target in " + owner);
            }
        }

        // Remove real instructions from first through last inclusive.
        AbstractInsnNode cur = first;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            boolean done = (cur == last);
            if (isRealInsn(cur)) {
                m.instructions.remove(cur);
            }
            if (done) {
                break;
            }
            cur = nxt;
        }

        // Remove the FrameNode immediately attached to targetLabel (before the next real instruction).
        for (AbstractInsnNode n = targetLabel.getNext(); n != null && !isRealInsn(n); n = n.getNext()) {
            if (n instanceof FrameNode) {
                m.instructions.remove(n);
                break;
            }
        }
    }

    static byte[] patchReplacementRequestSet(byte[] raw) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!RRS.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (isRrsPatched(cn)) {
            return null;
        }
        if (hasField(cn, BASE_REQUESTS_FIELD, "Ljava/util/List;")
                || hasMethod(cn, COMPLETE_WORK_NAME, COMPLETE_WORK_DESC)
                || hasMethod(cn, TAKE_BASE_NAME, TAKE_BASE_DESC)) {
            throw new IllegalStateException("Partial patch detected in ReplacementRequestSet");
        }

        MethodNode origComplete = findUniqueMethod(cn, "complete", "(L" + HOLDER_GETTER + ";)V");
        int origAccess = origComplete.access;
        String origSignature = origComplete.signature;

        // Transform origComplete in-place into private oalgo$completeWork(HolderGetter, List work).
        removeFinalizedThrowGuard(origComplete, RRS);

        // Shift all local slots >= 2 by +1 to make room for `List work` in slot 2.
        int updatedFullFrames = 0;
        for (AbstractInsnNode n = origComplete.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.var >= 2) {
                v.var += 1;
            } else if (n instanceof IincInsnNode ii && ii.var >= 2) {
                ii.var += 1;
            } else if (n instanceof FrameNode fn && fn.type == Opcodes.F_FULL) {
                List<Object> newLocals = new ArrayList<>(fn.local);
                newLocals.add(2, "java/util/List");
                fn.local = newLocals;
                updatedFullFrames++;
            }
        }
        if (updatedFullFrames != 2) {
            throw new IllegalStateException(
                "Expected 2 F_FULL frames in ReplacementRequestSet.complete, found " + updatedFullFrames
            );
        }

        // Replace every (ALOAD 0; GETFIELD RRS.requests) with (ALOAD 2).
        int replacedReads = 0;
        for (AbstractInsnNode n = origComplete.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                AbstractInsnNode nr = nextReal(v);
                if (nr instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals(RRS)
                        && fi.name.equals("requests")
                        && fi.desc.equals("Ljava/util/List;")) {
                    // Ensure there are no frames/labels splitting the pair.
                    if (v.getNext() == fi) {
                        origComplete.instructions.insertBefore(v, new VarInsnNode(Opcodes.ALOAD, 2));
                        next = fi.getNext();
                        origComplete.instructions.remove(v);
                        origComplete.instructions.remove(fi);
                        replacedReads++;
                    }
                }
            }
            n = next;
        }
        if (replacedReads != 10) {
            throw new IllegalStateException(
                "Expected 10 reads of this.requests in ReplacementRequestSet.complete, replaced " + replacedReads
            );
        }

        origComplete.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        origComplete.name = COMPLETE_WORK_NAME;
        origComplete.desc = COMPLETE_WORK_DESC;
        origComplete.signature = null;
        origComplete.localVariables = null;

        // Patch reopen() to take oalgo$baseRequests (clearing it) instead of reading this.requests directly.
        MethodNode reopen = findUniqueMethod(cn, "reopen", "()V");
        int patchedReopenReads = 0;
        for (AbstractInsnNode n = reopen.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(RRS)
                    && fi.name.equals("requests")
                    && fi.desc.equals("Ljava/util/List;")) {
                reopen.instructions.set(
                    fi,
                    new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RRS, TAKE_BASE_NAME, TAKE_BASE_DESC, false)
                );
                patchedReopenReads++;
            }
        }
        if (patchedReopenReads != 1) {
            throw new IllegalStateException(
                "Expected 1 read of this.requests in ReplacementRequestSet.reopen, found " + patchedReopenReads
            );
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            BASE_REQUESTS_FIELD,
            "Ljava/util/List;",
            null,
            null
        ));
        cn.methods.add(buildRrsCompleteWrapper(origAccess, origSignature));
        cn.methods.add(buildRrsTakeBaseMethod());

        byte[] out = emitAndVerify(cr, cn);
        ClassNode post = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(post, 0);
        if (!isRrsPatched(post)) {
            throw new IllegalStateException("Post-patch check failed for ReplacementRequestSet");
        }
        return out;
    }

    // =========================================================================
    // 3. DimensionBiomePlacement$SubBiomeRequestSet
    // =========================================================================

    static boolean isSbrsPatched(ClassNode cn) {
        MethodNode m = findUniqueMethod(cn, "complete", "(L" + HOLDER_GETTER + ";)V");
        List<AbstractInsnNode> seq = realInsns(m.instructions);
        if (seq.size() < 3) {
            return false;
        }
        if (!(seq.get(0) instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 0) {
            return false;
        }
        if (!(seq.get(1) instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != 0) {
            return false;
        }
        if (!(seq.get(2) instanceof FieldInsnNode fi)
                || fi.getOpcode() != Opcodes.GETFIELD
                || !fi.owner.equals(SBRS)
                || !fi.name.equals("requests")) {
            return false;
        }
        for (AbstractInsnNode n : seq) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals("java/lang/IllegalStateException")) {
                return false;
            }
        }
        return true;
    }

    static byte[] patchSubBiomeRequestSet(byte[] raw) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!SBRS.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (isSbrsPatched(cn)) {
            return null;
        }

        MethodNode m = findUniqueMethod(cn, "complete", "(L" + HOLDER_GETTER + ";)V");
        removeFinalizedThrowGuard(m, SBRS);

        byte[] out = emitAndVerify(cr, cn);
        ClassNode post = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(post, 0);
        if (!isSbrsPatched(post)) {
            throw new IllegalStateException("Post-patch check failed for SubBiomeRequestSet");
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 6) {
            throw new IllegalArgumentException(
                "Expected <coord.in> <coord.out> <rrs.in> <rrs.out> <sbrs.in> <sbrs.out>"
            );
        }
        int changed = 0;
        byte[] coordOut = patchCoordinator(Files.readAllBytes(Path.of(args[0])));
        if (coordOut != null) {
            Files.write(Path.of(args[1]), coordOut);
            changed++;
        }
        byte[] rrsOut = patchReplacementRequestSet(Files.readAllBytes(Path.of(args[2])));
        if (rrsOut != null) {
            Files.write(Path.of(args[3]), rrsOut);
            changed++;
        }
        byte[] sbrsOut = patchSubBiomeRequestSet(Files.readAllBytes(Path.of(args[4])));
        if (sbrsOut != null) {
            Files.write(Path.of(args[5]), sbrsOut);
            changed++;
        }
        System.out.println(changed == 0 ? "STATUS=ALREADY_PATCHED" : "STATUS=PATCHED changed=" + changed);
    }
}
"""

JAVA_UNIT_TEST_HARNESS = r"""
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

public final class BiolithEndRaceUnitTest {
    static final class ByteMapClassLoader extends ClassLoader {
        private final Map<String, byte[]> classes;

        ByteMapClassLoader(ClassLoader parent, Map<String, byte[]> classes) {
            super(parent);
            this.classes = classes;
        }

        @Override
        protected Class<?> findClass(String name) throws ClassNotFoundException {
            byte[] data = classes.get(name);
            if (data != null) {
                return defineClass(name, data, 0, data.length);
            }
            return super.findClass(name);
        }

        @Override
        protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            if (classes.containsKey(name)) {
                Class<?> c = findLoadedClass(name);
                if (c == null) {
                    c = findClass(name);
                }
                if (resolve) {
                    resolveClass(c);
                }
                return c;
            }
            return super.loadClass(name, resolve);
        }
    }

    static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError("ASSERTION_FAILED: " + msg);
        }
    }

    static Object getStaticField(Class<?> cls, String name) throws Exception {
        Field f = cls.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(null);
    }

    static void setStaticField(Class<?> cls, String name, Object val) throws Exception {
        Field f = cls.getDeclaredField(name);
        f.setAccessible(true);
        f.set(null, val);
    }

    static Object getField(Object obj, String name) throws Exception {
        Class<?> c = obj.getClass();
        while (c != null) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f.get(obj);
            } catch (NoSuchFieldException ignored) {
                c = c.getSuperclass();
            }
        }
        throw new NoSuchFieldException(name);
    }

    static String stateWorldId(Object state) throws Exception {
        if (state == null) return null;
        Method m = state.getClass().getMethod("getWorldId");
        return String.valueOf(m.invoke(state));
    }

    @SuppressWarnings("unchecked")
    static List<String> snapshotReplacementSummary(Object rrs) throws Exception {
        List<Object> reqs = (List<Object>) getField(rrs, "requests");
        List<String> out = new ArrayList<>();
        for (Object r : reqs) {
            Object biome = r.getClass().getMethod("biome").invoke(r);
            Object start = r.getClass().getMethod("start").invoke(r);
            Object end = r.getClass().getMethod("end").invoke(r);
            out.add(biome + ":" + start + "->" + end);
        }
        return out;
    }

    @SuppressWarnings("unchecked")
    static void addSampleRequests(
            ClassLoader cl,
            Object placement,
            net.minecraft.resources.ResourceKey targetBiome,
            net.minecraft.resources.ResourceKey rep1,
            net.minecraft.resources.ResourceKey rep2,
            net.minecraft.resources.ResourceKey sub1
    ) throws Exception {
        Class<?> rrsCls = Class.forName(
            "com.terraformersmc.biolith.impl.biome.DimensionBiomePlacement$ReplacementRequestSet", true, cl
        );
        Class<?> sbrsCls = Class.forName(
            "com.terraformersmc.biolith.impl.biome.DimensionBiomePlacement$SubBiomeRequestSet", true, cl
        );
        Class<?> dbpCls = Class.forName(
            "com.terraformersmc.biolith.impl.biome.DimensionBiomePlacement", true, cl
        );
        Class<?> critCls = Class.forName(
            "com.terraformersmc.biolith.api.biome.sub.Criterion", true, cl
        );

        Constructor<?> rrsCtor = rrsCls.getDeclaredConstructor(dbpCls, net.minecraft.resources.ResourceKey.class);
        rrsCtor.setAccessible(true);
        Object rrs = rrsCtor.newInstance(placement, targetBiome);
        Method rrsAdd = rrsCls.getDeclaredMethod(
            "addRequest", net.minecraft.resources.ResourceKey.class, double.class, boolean.class
        );
        rrsAdd.setAccessible(true);
        rrsAdd.invoke(rrs, rep1, 0.35d, false);
        rrsAdd.invoke(rrs, rep2, 0.25d, false);
        Map<Object, Object> repMap = (Map<Object, Object>) getField(placement, "replacementRequests");
        repMap.put(targetBiome, rrs);

        Constructor<?> sbrsCtor = sbrsCls.getDeclaredConstructor(dbpCls, net.minecraft.resources.ResourceKey.class);
        sbrsCtor.setAccessible(true);
        Object sbrs = sbrsCtor.newInstance(placement, targetBiome);
        Method sbrsAdd = sbrsCls.getDeclaredMethod(
            "addRequest", net.minecraft.resources.ResourceKey.class, critCls, boolean.class
        );
        sbrsAdd.setAccessible(true);
        sbrsAdd.invoke(sbrs, sub1, new com.terraformersmc.biolith.impl.biome.TestCriterion(), false);
        Map<Object, Object> subMap = (Map<Object, Object>) getField(placement, "subBiomeRequests");
        subMap.put(targetBiome, sbrs);
    }

    public static void main(String[] args) throws Exception {
        Map<String, byte[]> patchedMap = new HashMap<>();
        for (int i = 0; i < args.length; i += 2) {
            patchedMap.put(args[i], Files.readAllBytes(Path.of(args[i + 1])));
        }

        net.minecraft.resources.ResourceKey targetBiome =
            net.minecraft.resources.ResourceKey.of("minecraft", "end_highlands");
        net.minecraft.resources.ResourceKey repA =
            net.minecraft.resources.ResourceKey.of("nullscape", "crystal_peaks");
        net.minecraft.resources.ResourceKey repB =
            net.minecraft.resources.ResourceKey.of("nullscape", "shadowlands");
        net.minecraft.resources.ResourceKey subA =
            net.minecraft.resources.ResourceKey.of("nullscape", "void_barrens");

        net.minecraft.resources.ResourceKey mockEndKey =
            net.minecraft.resources.ResourceKey.of("quantum_quarry", "end_dimension_mock");
        net.minecraft.resources.ResourceKey otherEndKey =
            net.minecraft.resources.ResourceKey.of("custom", "extra_end");
        net.minecraft.resources.ResourceKey mockNetherKey =
            net.minecraft.resources.ResourceKey.of("quantum_quarry", "nether_dimension_mock");
        net.minecraft.resources.ResourceKey mockOverworldKey =
            net.minecraft.resources.ResourceKey.of("wcwt", "practice");

        // ---------------------------------------------------------------------
        // Run A: Mock dimensions arrive FIRST, canonical vanilla dimensions SECOND
        // ---------------------------------------------------------------------
        ByteMapClassLoader clA = new ByteMapClassLoader(BiolithEndRaceUnitTest.class.getClassLoader(), patchedMap);
        Class<?> coordA = Class.forName("com.terraformersmc.biolith.impl.biome.BiomeCoordinator", true, clA);
        Method startWorldA = coordA.getMethod("handleWorldStarting", net.minecraft.server.level.ServerLevel.class);
        Method stopServerA = coordA.getMethod("handleServerStopped", net.minecraft.server.MinecraftServer.class);
        setStaticField(coordA, "serverStarted", true);
        setStaticField(coordA, "biomeLookup", new net.minecraft.core.StubHolderGetter());

        Object endPlacementA = getStaticField(coordA, "END");
        addSampleRequests(clA, endPlacementA, targetBiome, repA, repB, subA);

        net.minecraft.server.level.ServerLevel mockEndA = new net.minecraft.server.level.ServerLevel(
            mockEndKey, net.minecraft.world.level.dimension.BuiltinDimensionTypes.END, 424242L
        );
        net.minecraft.server.level.ServerLevel canonEndA = new net.minecraft.server.level.ServerLevel(
            net.minecraft.world.level.Level.END, net.minecraft.world.level.dimension.BuiltinDimensionTypes.END, 424242L
        );
        net.minecraft.server.level.ServerLevel otherEndA = new net.minecraft.server.level.ServerLevel(
            otherEndKey, net.minecraft.world.level.dimension.BuiltinDimensionTypes.END, 424242L
        );

        // 1. Provisional bind on mock End first -> immediately ready for early biome/structure queries!
        startWorldA.invoke(null, mockEndA);
        check("quantum_quarry:end_dimension_mock".equals(stateWorldId(getStaticField(coordA, "END_STATE"))),
            "Provisional mock End should bind initially");
        check(getField(endPlacementA, "world") == mockEndA, "END.world should initially be mockEnd");
        @SuppressWarnings("unchecked")
        Map<Object, Object> repMapA = (Map<Object, Object>) getField(endPlacementA, "replacementRequests");
        Object rrsA = repMapA.get(targetBiome);
        List<?> concurrentSnapshot = (List<?>) getField(rrsA, "requests");
        check(concurrentSnapshot.size() == 3, "Expected 3 replacement entries (2 mods + vanilla), got " + concurrentSnapshot.size());

        // 2. Another non-canonical End arrives before canonical -> ignored!
        startWorldA.invoke(null, otherEndA);
        check("quantum_quarry:end_dimension_mock".equals(stateWorldId(getStaticField(coordA, "END_STATE"))),
            "Second non-canonical End must not preempt provisional End");

        // 3. Canonical minecraft:the_end arrives -> MUST promote cleanly without IllegalStateException!
        startWorldA.invoke(null, canonEndA);
        check("minecraft:the_end".equals(stateWorldId(getStaticField(coordA, "END_STATE"))),
            "Canonical minecraft:the_end must preempt quantum_quarry:end_dimension_mock");
        check(getField(endPlacementA, "world") == canonEndA,
            "END.world must now reference canonical minecraft:the_end");
        List<String> summaryMockFirst = snapshotReplacementSummary(rrsA);
        // Concurrent snapshot captured before promotion must still be readable and untouched.
        check(concurrentSnapshot.size() == 3, "Pre-promotion immutable snapshot must remain valid");
        try {
            ((List<Object>) getField(rrsA, "requests")).add(null);
            check(false, "Finalized ReplacementRequestSet.requests must remain immutable");
        } catch (UnsupportedOperationException expected) {
            // expected
        }

        // 4. Subsequent non-canonical End after canonical -> ignored!
        startWorldA.invoke(null, otherEndA);
        check("minecraft:the_end".equals(stateWorldId(getStaticField(coordA, "END_STATE"))),
            "Non-canonical End arriving after canonical must be ignored");

        // 5. Duplicate canonical call -> must remain bound without error.
        Object prevState = getStaticField(coordA, "END_STATE");
        startWorldA.invoke(null, canonEndA);
        check(getStaticField(coordA, "END_STATE") == prevState,
            "Duplicate canonical call must be a no-op");

        // 6. Nether race: mock Nether first, canonical minecraft:the_nether second.
        net.minecraft.server.level.ServerLevel mockNetherA = new net.minecraft.server.level.ServerLevel(
            mockNetherKey, net.minecraft.world.level.dimension.BuiltinDimensionTypes.NETHER, 424242L
        );
        net.minecraft.server.level.ServerLevel canonNetherA = new net.minecraft.server.level.ServerLevel(
            net.minecraft.world.level.Level.NETHER, net.minecraft.world.level.dimension.BuiltinDimensionTypes.NETHER, 424242L
        );
        startWorldA.invoke(null, mockNetherA);
        startWorldA.invoke(null, canonNetherA);
        check("minecraft:the_nether".equals(stateWorldId(getStaticField(coordA, "NETHER_STATE"))),
            "Canonical minecraft:the_nether must preempt quantum_quarry:nether_dimension_mock");

        // 7. Overworld race: mock Overworld first, canonical minecraft:overworld second.
        net.minecraft.server.level.ServerLevel mockOverworldA = new net.minecraft.server.level.ServerLevel(
            mockOverworldKey, net.minecraft.world.level.dimension.BuiltinDimensionTypes.OVERWORLD, 424242L
        );
        net.minecraft.server.level.ServerLevel canonOverworldA = new net.minecraft.server.level.ServerLevel(
            net.minecraft.world.level.Level.OVERWORLD, net.minecraft.world.level.dimension.BuiltinDimensionTypes.OVERWORLD, 424242L
        );
        startWorldA.invoke(null, mockOverworldA);
        startWorldA.invoke(null, canonOverworldA);
        check("minecraft:overworld".equals(stateWorldId(getStaticField(coordA, "OVERWORLD_STATE"))),
            "Canonical minecraft:overworld must preempt wcwt:practice");

        // 8. Server stop -> reopen() must succeed and allow clean restart.
        stopServerA.invoke(null, new Object[]{null});
        check(getStaticField(coordA, "END_STATE") == null, "serverStopped must clear END_STATE");
        check(getField(rrsA, "oalgo$baseRequests") == null, "reopen must clear oalgo$baseRequests");
        check(!((Boolean) getField(rrsA, "finalized")), "reopen must reset finalized=false");

        // Restart cleanly after stop (custom-only End fallback test).
        setStaticField(coordA, "serverStarted", true);
        setStaticField(coordA, "biomeLookup", new net.minecraft.core.StubHolderGetter());
        startWorldA.invoke(null, otherEndA);
        check("custom:extra_end".equals(stateWorldId(getStaticField(coordA, "END_STATE"))),
            "Custom-only End fallback must work when canonical End is absent");

        // ---------------------------------------------------------------------
        // Run B: Canonical minecraft:the_end arrives FIRST, mock End SECOND
        // Verify deterministic bit-for-bit identical replacement order/ranges!
        // ---------------------------------------------------------------------
        ByteMapClassLoader clB = new ByteMapClassLoader(BiolithEndRaceUnitTest.class.getClassLoader(), patchedMap);
        Class<?> coordB = Class.forName("com.terraformersmc.biolith.impl.biome.BiomeCoordinator", true, clB);
        Method startWorldB = coordB.getMethod("handleWorldStarting", net.minecraft.server.level.ServerLevel.class);
        setStaticField(coordB, "serverStarted", true);
        setStaticField(coordB, "biomeLookup", new net.minecraft.core.StubHolderGetter());

        Object endPlacementB = getStaticField(coordB, "END");
        addSampleRequests(clB, endPlacementB, targetBiome, repA, repB, subA);

        net.minecraft.server.level.ServerLevel canonEndB = new net.minecraft.server.level.ServerLevel(
            net.minecraft.world.level.Level.END, net.minecraft.world.level.dimension.BuiltinDimensionTypes.END, 424242L
        );
        net.minecraft.server.level.ServerLevel mockEndB = new net.minecraft.server.level.ServerLevel(
            mockEndKey, net.minecraft.world.level.dimension.BuiltinDimensionTypes.END, 424242L
        );
        startWorldB.invoke(null, canonEndB);
        startWorldB.invoke(null, mockEndB);
        check("minecraft:the_end".equals(stateWorldId(getStaticField(coordB, "END_STATE"))),
            "Canonical-first must stay bound to minecraft:the_end");
        @SuppressWarnings("unchecked")
        Map<Object, Object> repMapB = (Map<Object, Object>) getField(endPlacementB, "replacementRequests");
        List<String> summaryCanonFirst = snapshotReplacementSummary(repMapB.get(targetBiome));

        check(summaryMockFirst.equals(summaryCanonFirst),
            "Replacement order/ranges must be identical regardless of dimension load order!\n"
                + "  mock-first:  " + summaryMockFirst + "\n"
                + "  canon-first: " + summaryCanonFirst);

        System.out.println("UNIT_TESTS=PASS order=" + summaryCanonFirst);
    }
}
"""

JAVA_TEST_STUBS: dict[str, str] = {
    "org/slf4j/Logger.java": """
package org.slf4j;
public interface Logger {
    void info(String msg);
    void info(String msg, Object a);
    void info(String msg, Object a, Object b);
    void debug(String msg, Object a, Object b);
    void warn(String msg);
    void error(String msg, Object a);
}
""",
    "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
import java.util.Objects;
public final class Identifier {
    private final String ns;
    private final String path;
    private Identifier(String ns, String path) { this.ns = ns; this.path = path; }
    public static Identifier fromNamespaceAndPath(String ns, String path) { return new Identifier(ns, path); }
    public String toDebugFileName() { return ns + "_" + path; }
    @Override public boolean equals(Object o) {
        return o instanceof Identifier id && Objects.equals(ns, id.ns) && Objects.equals(path, id.path);
    }
    @Override public int hashCode() { return Objects.hash(ns, path); }
    @Override public String toString() { return ns + ":" + path; }
}
""",
    "net/minecraft/resources/ResourceKey.java": """
package net.minecraft.resources;
import java.util.Objects;
public final class ResourceKey<T> {
    private final Identifier id;
    private ResourceKey(Identifier id) { this.id = id; }
    public static <T> ResourceKey<T> of(String ns, String path) {
        return new ResourceKey<>(Identifier.fromNamespaceAndPath(ns, path));
    }
    public static <T> ResourceKey<T> create(ResourceKey<?> reg, Identifier id) {
        return new ResourceKey<>(id);
    }
    public Identifier identifier() { return id; }
    @Override public boolean equals(Object o) {
        return o instanceof ResourceKey<?> k && Objects.equals(id, k.id);
    }
    @Override public int hashCode() { return Objects.hashCode(id); }
    @Override public String toString() { return id.toString(); }
}
""",
    "net/minecraft/core/registries/Registries.java": """
package net.minecraft.core.registries;
import net.minecraft.resources.ResourceKey;
public final class Registries {
    public static final ResourceKey<Object> LEVEL_STEM = ResourceKey.of("minecraft", "dimension");
    public static final ResourceKey<Object> BIOME = ResourceKey.of("minecraft", "worldgen/biome");
}
""",
    "net/minecraft/world/level/dimension/DimensionType.java": """
package net.minecraft.world.level.dimension;
public final class DimensionType {}
""",
    "net/minecraft/world/level/dimension/LevelStem.java": """
package net.minecraft.world.level.dimension;
public final class LevelStem {}
""",
    "net/minecraft/world/level/dimension/BuiltinDimensionTypes.java": """
package net.minecraft.world.level.dimension;
import net.minecraft.resources.ResourceKey;
public final class BuiltinDimensionTypes {
    public static final ResourceKey<DimensionType> OVERWORLD = ResourceKey.of("minecraft", "overworld");
    public static final ResourceKey<DimensionType> NETHER = ResourceKey.of("minecraft", "the_nether");
    public static final ResourceKey<DimensionType> END = ResourceKey.of("minecraft", "the_end");
}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
import net.minecraft.resources.ResourceKey;
public abstract class Level {
    public static final ResourceKey<Level> OVERWORLD = ResourceKey.of("minecraft", "overworld");
    public static final ResourceKey<Level> NETHER = ResourceKey.of("minecraft", "the_nether");
    public static final ResourceKey<Level> END = ResourceKey.of("minecraft", "the_end");
}
""",
    "net/minecraft/world/level/biome/Biome.java": """
package net.minecraft.world.level.biome;
public final class Biome {}
""",
    "net/minecraft/world/level/biome/Biomes.java": """
package net.minecraft.world.level.biome;
import net.minecraft.resources.ResourceKey;
public final class Biomes {
    public static final ResourceKey<Biome> THE_END = ResourceKey.of("minecraft", "the_end");
    public static final ResourceKey<Biome> SMALL_END_ISLANDS = ResourceKey.of("minecraft", "small_end_islands");
    public static final ResourceKey<Biome> END_BARRENS = ResourceKey.of("minecraft", "end_barrens");
    public static final ResourceKey<Biome> END_MIDLANDS = ResourceKey.of("minecraft", "end_midlands");
    public static final ResourceKey<Biome> END_HIGHLANDS = ResourceKey.of("minecraft", "end_highlands");
}
""",
    "net/minecraft/world/level/biome/Climate.java": """
package net.minecraft.world.level.biome;
public final class Climate {
    public static final class Parameter {
        public static Parameter span(float a, float b) { return new Parameter(); }
    }
    public static final class ParameterPoint {}
    public static final class TargetPoint {}
    public static final class RTree<T> {
        public static final class Leaf<T> {
            public final T value;
            public Leaf(ParameterPoint p, T v) { this.value = v; }
        }
    }
    public static ParameterPoint parameters(float a, float b, float c, float d, float e, float f, float g) {
        return new ParameterPoint();
    }
}
""",
    "net/minecraft/util/InclusiveRange.java": """
package net.minecraft.util;
public final class InclusiveRange<T extends Comparable<T>> {
    public InclusiveRange(T min, T max) {}
}
""",
    "net/minecraft/core/Vec3i.java": """
package net.minecraft.core;
public class Vec3i {}
""",
    "net/minecraft/core/Holder.java": """
package net.minecraft.core;
import java.util.Optional;
import net.minecraft.resources.ResourceKey;
public interface Holder<T> {
    Optional<ResourceKey<T>> unwrapKey();
    final class Reference<T> implements Holder<T> {
        private final ResourceKey<T> key;
        public Reference(ResourceKey<T> key) { this.key = key; }
        @Override public Optional<ResourceKey<T>> unwrapKey() { return Optional.ofNullable(key); }
    }
}
""",
    "net/minecraft/core/HolderGetter.java": """
package net.minecraft.core;
import net.minecraft.resources.ResourceKey;
public interface HolderGetter<T> {
    Holder.Reference<T> getOrThrow(ResourceKey<T> key);
}
""",
    "net/minecraft/core/StubHolderGetter.java": """
package net.minecraft.core;
import net.minecraft.resources.ResourceKey;
public final class StubHolderGetter<T> implements HolderGetter<T> {
    @Override public Holder.Reference<T> getOrThrow(ResourceKey<T> key) {
        return new Holder.Reference<>(key);
    }
}
""",
    "net/minecraft/core/Registry.java": """
package net.minecraft.core;
public interface Registry<T> extends HolderGetter<T> {}
""",
    "net/minecraft/core/RegistryAccess.java": """
package net.minecraft.core;
import java.util.Optional;
import net.minecraft.resources.ResourceKey;
public interface RegistryAccess {
    <E> Registry<E> lookupOrThrow(ResourceKey<? extends Registry<E>> key);
    <E> Optional<Registry<E>> lookup(ResourceKey<? extends Registry<E>> key);
    interface Frozen extends RegistryAccess {}
}
""",
    "net/minecraft/core/LayeredRegistryAccess.java": """
package net.minecraft.core;
public class LayeredRegistryAccess<T> {
    public RegistryAccess.Frozen compositeAccess() { return null; }
}
""",
    "net/minecraft/server/RegistryLayer.java": """
package net.minecraft.server;
public enum RegistryLayer {}
""",
    "net/minecraft/server/MinecraftServer.java": """
package net.minecraft.server;
import net.minecraft.core.LayeredRegistryAccess;
public class MinecraftServer {
    public LayeredRegistryAccess<RegistryLayer> registries() { return null; }
}
""",
    "net/minecraft/world/level/saveddata/SavedData.java": """
package net.minecraft.world.level.saveddata;
public abstract class SavedData {
    public void setDirty() {}
}
""",
    "net/minecraft/world/level/saveddata/SavedDataType.java": """
package net.minecraft.world.level.saveddata;
import java.util.function.Supplier;
public final class SavedDataType<T extends SavedData> {
    public final Supplier<T> factory;
    public SavedDataType(Supplier<T> factory) { this.factory = factory; }
}
""",
    "net/minecraft/world/level/storage/SavedDataStorage.java": """
package net.minecraft.world.level.storage;
import java.util.HashMap;
import java.util.Map;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;
public class SavedDataStorage {
    private final Map<SavedDataType<?>, SavedData> cache = new HashMap<>();
    @SuppressWarnings("unchecked")
    public <T extends SavedData> T computeIfAbsent(SavedDataType<T> type) {
        return (T) cache.computeIfAbsent(type, t -> t.factory.get());
    }
    public void saveAndJoin() {}
}
""",
    "net/minecraft/server/level/ServerLevel.java": """
package net.minecraft.server.level;
import net.minecraft.core.Holder;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.storage.SavedDataStorage;
public class ServerLevel extends Level {
    private final ResourceKey<Level> dimKey;
    private final Holder<DimensionType> dimType;
    private final long seed;
    private final SavedDataStorage storage = new SavedDataStorage();
    public ServerLevel(ResourceKey<Level> dimKey, ResourceKey<DimensionType> dimTypeKey, long seed) {
        this.dimKey = dimKey;
        this.dimType = new Holder.Reference<>(dimTypeKey);
        this.seed = seed;
    }
    public ResourceKey<Level> dimension() { return dimKey; }
    public Holder<DimensionType> dimensionTypeRegistration() { return dimType; }
    public SavedDataStorage getDataStorage() { return storage; }
    public long getSeed() { return seed; }
}
""",
    "com/mojang/datafixers/util/Pair.java": """
package com.mojang.datafixers.util;
public final class Pair<F, S> {
    private final F first;
    private final S second;
    public Pair(F f, S s) { this.first = f; this.second = s; }
    public F getFirst() { return first; }
    public S getSecond() { return second; }
}
""",
    "com/terraformersmc/biolith/impl/Biolith.java": """
package com.terraformersmc.biolith.impl;
import org.slf4j.Logger;
public final class Biolith {
    public static final Logger LOGGER = new Logger() {
        @Override public void info(String m) {}
        @Override public void info(String m, Object a) {}
        @Override public void info(String m, Object a, Object b) {}
        @Override public void debug(String m, Object a, Object b) {}
        @Override public void warn(String m) {}
        @Override public void error(String m, Object a) {}
    };
    public static com.terraformersmc.biolith.impl.config.BiolithConfigManager getConfigManager() {
        return new com.terraformersmc.biolith.impl.config.BiolithConfigManager();
    }
}
""",
    "com/terraformersmc/biolith/impl/config/BiolithGeneralConfig.java": """
package com.terraformersmc.biolith.impl.config;
public final class BiolithGeneralConfig {
    public int getEndReplacementScale() { return 1; }
    public int getNetherReplacementScale() { return 1; }
    public int getOverworldReplacementScale() { return 1; }
}
""",
    "com/terraformersmc/biolith/impl/config/BiolithConfigManager.java": """
package com.terraformersmc.biolith.impl.config;
public final class BiolithConfigManager {
    public BiolithGeneralConfig getGeneralConfig() { return new BiolithGeneralConfig(); }
}
""",
    "com/terraformersmc/biolith/impl/config/BiolithState.java": """
package com.terraformersmc.biolith.impl.config;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;
public class BiolithState extends SavedData {
    private final LinkedHashMap<ResourceKey<Biome>, LinkedHashSet<ResourceKey<Biome>>> map = new LinkedHashMap<>();
    private final ServerLevel world;
    public BiolithState(ServerLevel world) { this.world = world; }
    public static SavedDataType<BiolithState> getPersistentStateType(ServerLevel world) {
        return new SavedDataType<>(() -> new BiolithState(world));
    }
    public Identifier getWorldId() { return world.dimension().identifier(); }
    public void write() {}
    public Stream<ResourceKey<Biome>> getBiomeReplacements(ResourceKey<Biome> key) {
        LinkedHashSet<ResourceKey<Biome>> set = map.get(key);
        return set == null ? Stream.empty() : set.stream();
    }
    public void addBiomeReplacements(ResourceKey<Biome> key, Stream<ResourceKey<Biome>> replacements) {
        map.computeIfAbsent(key, k -> new LinkedHashSet<>())
            .addAll(replacements.collect(Collectors.toList()));
    }
}
""",
    "com/terraformersmc/biolith/impl/compat/BiolithCompat.java": """
package com.terraformersmc.biolith.impl.compat;
public final class BiolithCompat {
    public static boolean COMPAT_TERRABLENDER = false;
}
""",
    "com/terraformersmc/biolith/impl/compat/TerraBlenderCompat.java": """
package com.terraformersmc.biolith.impl.compat;
public interface TerraBlenderCompat { void registerSurfaceRules(); }
""",
    "com/terraformersmc/biolith/impl/platform/services/PlatformHelper.java": """
package com.terraformersmc.biolith.impl.platform.services;
import com.terraformersmc.biolith.impl.compat.TerraBlenderCompat;
public interface PlatformHelper { TerraBlenderCompat getTerraBlenderCompat(); }
""",
    "com/terraformersmc/biolith/impl/platform/Services.java": """
package com.terraformersmc.biolith.impl.platform;
import com.terraformersmc.biolith.impl.platform.services.PlatformHelper;
public final class Services { public static PlatformHelper PLATFORM; }
""",
    "com/terraformersmc/biolith/impl/noise/OpenSimplexNoise2.java": """
package com.terraformersmc.biolith.impl.noise;
public final class OpenSimplexNoise2 {
    public final long seed;
    public OpenSimplexNoise2(long seed) { this.seed = seed; }
}
""",
    "com/terraformersmc/biolith/api/biome/BiolithFittestNodes.java": """
package com.terraformersmc.biolith.api.biome;
public final class BiolithFittestNodes<T> {}
""",
    "com/terraformersmc/biolith/impl/commands/BiolithDescribeCommand.java": """
package com.terraformersmc.biolith.impl.commands;
public final class BiolithDescribeCommand {
    public static final class DescribeBiomeData {}
}
""",
    "com/terraformersmc/biolith/api/biome/sub/Criterion.java": """
package com.terraformersmc.biolith.api.biome.sub;
import com.terraformersmc.biolith.api.biome.BiolithFittestNodes;
import com.terraformersmc.biolith.impl.biome.DimensionBiomePlacement;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderGetter;
import net.minecraft.util.InclusiveRange;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.Climate;
public interface Criterion {
    boolean matches(BiolithFittestNodes<Holder<Biome>> n, DimensionBiomePlacement p, Climate.TargetPoint t, InclusiveRange<Float> r, float v);
    void complete(HolderGetter<Biome> getter);
    void reopen();
}
""",
    "com/terraformersmc/biolith/impl/biome/TestCriterion.java": """
package com.terraformersmc.biolith.impl.biome;
import com.terraformersmc.biolith.api.biome.BiolithFittestNodes;
import com.terraformersmc.biolith.api.biome.sub.Criterion;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderGetter;
import net.minecraft.util.InclusiveRange;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.Climate;
public final class TestCriterion implements Criterion {
    public int completeCount;
    @Override public boolean matches(BiolithFittestNodes<Holder<Biome>> n, DimensionBiomePlacement p, Climate.TargetPoint t, InclusiveRange<Float> r, float v) { return true; }
    @Override public void complete(HolderGetter<Biome> getter) { completeCount++; }
    @Override public void reopen() {}
}
""",
    "com/terraformersmc/biolith/impl/biome/VanillaEndBiomeParameters.java": """
package com.terraformersmc.biolith.impl.biome;
import net.minecraft.world.level.biome.Climate;
public final class VanillaEndBiomeParameters {
    public static final Climate.ParameterPoint NOISE_SMALL_END_ISLANDS = new Climate.ParameterPoint();
    public static final Climate.ParameterPoint NOISE_END_BARRENS = new Climate.ParameterPoint();
    public static final Climate.ParameterPoint NOISE_END_MIDLANDS = new Climate.ParameterPoint();
    public static final Climate.ParameterPoint NOISE_END_HIGHLANDS = new Climate.ParameterPoint();
}
""",
}

RUNTIME_JAR_CLASSES_FOR_TEST = (
    COORD_CLASS,
    RRS_CLASS,
    SBRS_CLASS,
    "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement.class",
    "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$PlacementRequest.class",
    "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$RemovalRequest.class",
    "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$ReplacementRequest.class",
    "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement$SubBiomeRequest.class",
    "com/terraformersmc/biolith/impl/biome/EndBiomePlacement.class",
    "com/terraformersmc/biolith/impl/biome/NetherBiomePlacement.class",
    "com/terraformersmc/biolith/impl/biome/OverworldBiomePlacement.class",
)


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        return path / JAR_NAME
    return path


def rewrite_jar_safe(jar_path: Path, replacements: dict[str, bytes]) -> int:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped_sigs = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        stripped_sigs += 1
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    is_nested_jar = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise ValueError(f"Nested jar not ZIP_STORED: {info.filename}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        return stripped_sigs
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compute_replacements(jar: Path, asm_cp: str) -> tuple[dict[str, bytes], str]:
    """Return ({entry_name: patched_bytes}, log_line). Empty dict means already patched."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="biolith_end_race_") as td:
        tmp = Path(td)
        io_paths: list[tuple[str, Path, Path]] = []
        with zipfile.ZipFile(jar, "r") as zf:
            names = set(zf.namelist())
            for idx, entry in enumerate(TARGET_CLASSES):
                if entry not in names:
                    raise RuntimeError(f"Missing {entry} in {jar.name}")
                in_p = tmp / f"c{idx}.in.class"
                out_p = tmp / f"c{idx}.out.class"
                in_p.write_bytes(zf.read(entry))
                io_paths.append((entry, in_p, out_p))

        src = tmp / "PatchBiolithEndRace.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        res_c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        cli_args: list[str] = []
        for _, in_p, out_p in io_paths:
            cli_args.extend([str(in_p), str(out_p)])

        res_r = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchBiolithEndRace", *cli_args],
            capture_output=True,
            text=True,
        )
        if res_r.returncode != 0:
            raise RuntimeError(f"PatchBiolithEndRace failed:\n{res_r.stdout}\n{res_r.stderr}")

        replacements: dict[str, bytes] = {}
        for entry, _, out_p in io_paths:
            if out_p.is_file():
                replacements[entry] = out_p.read_bytes()
        return replacements, res_r.stdout.strip()


def apply_patch(jar: Path, asm_cp: str) -> tuple[bool, str]:
    replacements, log = compute_replacements(jar, asm_cp)
    if not replacements:
        return False, log
    stripped = rewrite_jar_safe(jar, replacements)
    if stripped:
        log += f" stripped_sigs={stripped}"
    return True, log


def run_behavioral_unit_tests(patched_jar: Path) -> str:
    """Execute JVM unit tests with -Xverify:all against the actual patched Biolith classes."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="biolith_end_race_ut_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        extracted_dir = tmp / "extracted"
        classes_dir.mkdir(parents=True, exist_ok=True)
        extracted_dir.mkdir(parents=True, exist_ok=True)

        java_files: list[str] = []
        for rel, content in JAVA_TEST_STUBS.items():
            f = src_root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
            java_files.append(str(f))

        harness = src_root / "BiolithEndRaceUnitTest.java"
        harness.write_text(JAVA_UNIT_TEST_HARNESS, encoding="utf-8")
        java_files.append(str(harness))

        # Stub DimensionBiomePlacement only for compiling TestCriterion; at runtime the real class from JAR loads.
        dbp_stub = src_root / "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement.java"
        dbp_stub.parent.mkdir(parents=True, exist_ok=True)
        dbp_stub.write_text(
            "package com.terraformersmc.biolith.impl.biome; public abstract class DimensionBiomePlacement {}\n",
            encoding="utf-8",
        )
        java_files.append(str(dbp_stub))

        res_c = subprocess.run(
            [javac, "-d", str(classes_dir), *java_files],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"unit-test javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        # Remove compile-only DimensionBiomePlacement stub so real JAR bytecode is loaded via ByteMapClassLoader.
        stub_cls = classes_dir / "com/terraformersmc/biolith/impl/biome/DimensionBiomePlacement.class"
        if stub_cls.exists():
            stub_cls.unlink()

        cli_pairs: list[str] = []
        with zipfile.ZipFile(patched_jar, "r") as zf:
            for idx, entry in enumerate(RUNTIME_JAR_CLASSES_FOR_TEST):
                dot_name = entry[:-6].replace("/", ".")
                out_p = extracted_dir / f"cls_{idx}.class"
                out_p.write_bytes(zf.read(entry))
                cli_pairs.extend([dot_name, str(out_p)])

        res_r = subprocess.run(
            [java, "-Xverify:all", "-cp", str(classes_dir), "BiolithEndRaceUnitTest", *cli_pairs],
            capture_output=True,
            text=True,
        )
        if res_r.returncode != 0:
            raise RuntimeError(f"unit-test java failed:\n{res_r.stdout}\n{res_r.stderr}")
        return res_r.stdout.strip()


def self_test(jar: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="biolith_end_race_st_") as td:
        tmp = Path(td)
        first = tmp / "first.jar"
        second = tmp / "second.jar"
        shutil.copy2(jar, first)
        shutil.copy2(jar, second)

        changed1, log1 = apply_patch(first, asm_cp)
        digest1 = sha256_file(first)
        changed2, log2 = apply_patch(first, asm_cp)
        idempotent = (not changed2) and (sha256_file(first) == digest1)

        pending_after, _ = compute_replacements(first, asm_cp)
        check_ok = not pending_after

        apply_patch(second, asm_cp)
        deterministic = sha256_file(second) == digest1

        target_set = set(TARGET_CLASSES)
        with zipfile.ZipFile(jar, "r") as old, zipfile.ZipFile(first, "r") as new:
            expected_names = [n for n in old.namelist() if not is_signature_entry(n)]
            same_names = expected_names == new.namelist()
            other_diff = [n for n in expected_names if n not in target_set and old.read(n) != new.read(n)]
            no_sigs = not any(is_signature_entry(n) for n in new.namelist())
            nested_stored = all(
                info.compress_type == zipfile.ZIP_STORED
                for info in new.infolist()
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            )
            bad = new.testzip()

        ut_out = run_behavioral_unit_tests(first)
        ut_ok = "UNIT_TESTS=PASS" in ut_out

        print(f"APPLY_1: {log1} | APPLY_2: {log2} | {ut_out}")
        print(
            f"SELF_TEST: changed={changed1} IDEM={idempotent} DET={deterministic} "
            f"CHECK_OK={check_ok} UNIT_OK={ut_ok} names={same_names} "
            f"other_diff={len(other_diff)} no_sigs={no_sigs} nested_stored={nested_stored} testzip={bad}"
        )
        ok = (
            idempotent
            and deterministic
            and check_ok
            and ut_ok
            and same_names
            and not other_diff
            and no_sigs
            and nested_stored
            and bad is None
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched; never modifies jar")
    mode.add_argument("--apply", action="store_true", help="Apply patch atomically in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and JVM unit tests")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jar", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    args = parser.parse_args()

    jar = resolve_jar(args.jar)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.self_test:
        try:
            return self_test(jar, asm_cp)
        except Exception as exc:
            print(f"ERROR self-test: {exc}", file=sys.stderr)
            return 1

    try:
        if args.check:
            pending, log = compute_replacements(jar, asm_cp)
            if not pending:
                print(f"{jar.name}: PATCHED ({log})")
                return 0
            print(f"{jar.name}: UNPATCHED ({log})")
            return 1

        changed, log = apply_patch(jar, asm_cp)
        digest = sha256_file(jar)
        state = "PATCHED_OK" if changed else "ALREADY_PATCHED"
        print(f"{jar.name}: {state} ({log}) sha256={digest}")
        return 0
    except Exception as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
