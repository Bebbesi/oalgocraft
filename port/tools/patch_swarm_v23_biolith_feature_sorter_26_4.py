#!/usr/bin/env python3
"""
v23 Worldgen Speed Optimization patcher for Quark-Suite-26.4.jar (MC 26.4).

Eliminates the O(E * (V + E)) / O(N^3) graph-reachability bottleneck in Biolith's
`com.terraformersmc.biolith.impl.feature.ResilientPlacedFeatureIndexer.collectIndexedFeatures`
(documented 30-50s server-thread stall on first chunk / world creation across 447 biomes):

- Root cause: For EVERY placed feature in EVERY biome (~40,000-60,000 edges across 447 biomes),
  `collectIndexedFeatures` calls `Graphs.reachableNodes(graph, curr).contains(prev)`, which runs
  a full BFS over the entire reachable subgraph (across all later generation steps) and allocates
  a new `ImmutableSet` of thousands of nodes — even when `prev -> curr` already exists in `graph`
  or when `prev.step < curr.step` (where a cycle is mathematically impossible).
- Fix: Replaces the per-edge `Graphs.reachableNodes` + `putEdge` block with a private static
  helper `oalgo$tryPutEdgeOrCycle(MutableGraph, IndexedFeature, IndexedFeature)` that preserves
  100% identical cycle-breaking and topological-order semantics while running in near-O(V+E):
  1. O(1) self-edge fast-path (`prev.equals(curr)` -> returns true to drop edge).
  2. O(1) existing-edge fast-path (`graph.hasEdgeConnecting(prev, curr)` -> returns false; already
     present in the acyclic graph, cannot form a cycle).
  3. O(1) cross-step monotonicity fast-path: every edge added has `u.step <= v.step`, so no path
     from `curr` can ever reach `prev` when `prev.step < curr.step`.
  4. Same-step early-exit DFS (`prev.step == curr.step && graph.nodes().contains(curr)`): traverses
     ONLY successors in the same generation `step` and exits immediately upon reaching `prev`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "Quark-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchBiolithFeatureSorter {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS =
            "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer.class";
    private static final String OWNER =
            "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer";
    private static final String INDEXED_FEATURE =
            "com/terraformersmc/biolith/impl/feature/ResilientPlacedFeatureIndexer$IndexedFeature";
    private static final String MUTABLE_GRAPH = "com/google/common/graph/MutableGraph";
    private static final String GRAPHS = "com/google/common/graph/Graphs";
    private static final String HELPER_NAME = "oalgo$tryPutEdgeOrCycle";
    private static final String HELPER_DESC =
            "(L" + MUTABLE_GRAPH + ";L" + INDEXED_FEATURE + ";L" + INDEXED_FEATURE + ";)Z";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/")
                && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildHelperMethod() {
        // private static boolean oalgo$tryPutEdgeOrCycle(MutableGraph graph, IndexedFeature prev, IndexedFeature curr)
        // Locals:
        //   0: MutableGraph graph
        //   1: IndexedFeature prev
        //   2: IndexedFeature curr
        //   3: int step
        //   4: ArrayDeque stack
        //   5: HashSet visited
        //   6: IndexedFeature u
        //   7: Iterator it
        //   8: IndexedFeature next
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null);
        InsnList il = m.instructions;

        LabelNode lNotSelf = new LabelNode();
        LabelNode lNotExisting = new LabelNode();
        LabelNode lPutEdge = new LabelNode();
        LabelNode lWhileHead = new LabelNode();
        LabelNode lForHead = new LabelNode();
        LabelNode lForContinue = new LabelNode();

        // 1. if (prev.equals(curr)) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INDEXED_FEATURE, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotSelf));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // 2. if (graph.hasEdgeConnecting(prev, curr)) return false;
        il.add(lNotSelf);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{MUTABLE_GRAPH, INDEXED_FEATURE, INDEXED_FEATURE},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MUTABLE_GRAPH, "hasEdgeConnecting",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotExisting));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // 3. int step = curr.step();
        //    if (prev.step() == step && graph.nodes().contains(curr)) { same-step DFS }
        il.add(lNotExisting);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{MUTABLE_GRAPH, INDEXED_FEATURE, INDEXED_FEATURE},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INDEXED_FEATURE, "step", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INDEXED_FEATURE, "step", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lPutEdge));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MUTABLE_GRAPH, "nodes", "()Ljava/util/Set;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPutEdge));

        // ArrayDeque stack = new ArrayDeque();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayDeque"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayDeque", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // HashSet visited = new HashSet();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // stack.push(curr); visited.add(curr);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "push", "(Ljava/lang/Object;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        // while (!stack.isEmpty())
        il.add(lWhileHead);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{MUTABLE_GRAPH, INDEXED_FEATURE, INDEXED_FEATURE, Opcodes.INTEGER,
                        "java/util/ArrayDeque", "java/util/HashSet"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lPutEdge));

        // IndexedFeature u = (IndexedFeature) stack.pop();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "pop", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INDEXED_FEATURE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Iterator it = graph.successors(u).iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MUTABLE_GRAPH, "successors",
                "(Ljava/lang/Object;)Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator",
                "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // while (it.hasNext())
        il.add(lForHead);
        il.add(new FrameNode(Opcodes.F_FULL, 8,
                new Object[]{MUTABLE_GRAPH, INDEXED_FEATURE, INDEXED_FEATURE, Opcodes.INTEGER,
                        "java/util/ArrayDeque", "java/util/HashSet", INDEXED_FEATURE, "java/util/Iterator"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lWhileHead));

        // IndexedFeature next = (IndexedFeature) it.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INDEXED_FEATURE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // if (next.step() != step) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INDEXED_FEATURE, "step", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lForHead));

        // if (next.equals(prev)) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INDEXED_FEATURE, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lForContinue));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // if (visited.add(next)) stack.push(next);
        il.add(lForContinue);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
                new Object[]{MUTABLE_GRAPH, INDEXED_FEATURE, INDEXED_FEATURE, Opcodes.INTEGER,
                        "java/util/ArrayDeque", "java/util/HashSet", INDEXED_FEATURE, "java/util/Iterator",
                        INDEXED_FEATURE},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lForHead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "push", "(Ljava/lang/Object;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lForHead));

        // 4. graph.putEdge(prev, curr); return false;
        il.add(lPutEdge);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{MUTABLE_GRAPH, INDEXED_FEATURE, INDEXED_FEATURE, Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MUTABLE_GRAPH, "putEdge",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        return m;
    }

    private static byte[] patchIndexer(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode mn = findMethod(cn, "collectIndexedFeatures",
                "(Ljava/util/List;Ljava/util/function/Function;)Ljava/util/List;");
        if (mn == null) {
            throw new IllegalStateException("Missing ResilientPlacedFeatureIndexer.collectIndexedFeatures");
        }

        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        boolean callsHelper = hasMethodCall(mn, OWNER, HELPER_NAME);
        boolean callsReachable = hasMethodCall(mn, GRAPHS, "reachableNodes");

        if (hasHelper && callsHelper && !callsReachable) {
            return null;
        }
        if (!callsReachable) {
            throw new IllegalStateException("Unexpected bytecode: neither patched nor calling Graphs.reachableNodes");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: ResilientPlacedFeatureIndexer still calls Graphs.reachableNodes");
        }

        // Locate anchor: ASTORE 11 (curr = new IndexedFeature(holder, step))
        // followed by: ALOAD 3, INVOKEINTERFACE MutableGraph.nodes(), ..., INVOKESTATIC Graphs.reachableNodes, ..., IFEQ lPutEdge
        // and the GOTO lAfterPut after logger.info("Dropping cycle-forming edge...")
        // and the catch block before lAfterPut.
        VarInsnNode astore11 = null;
        MethodInsnNode reachableCall = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.owner.equals(GRAPHS)
                    && min.name.equals("reachableNodes")) {
                reachableCall = min;
                break;
            }
        }
        if (reachableCall == null) {
            throw new IllegalStateException("Could not locate Graphs.reachableNodes call");
        }

        // Walk backwards from reachableCall to find ASTORE 11
        for (AbstractInsnNode p = reachableCall.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ASTORE && vin.var == 11) {
                astore11 = vin;
                break;
            }
        }
        if (astore11 == null) {
            throw new IllegalStateException("Could not locate ASTORE 11 before Graphs.reachableNodes");
        }

        // Walk forwards from reachableCall to find IFEQ (jumping to putEdge block)
        JumpInsnNode ifeqPutEdge = null;
        for (AbstractInsnNode n = reachableCall.getNext(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFEQ) {
                ifeqPutEdge = jin;
                break;
            }
        }
        if (ifeqPutEdge == null) {
            throw new IllegalStateException("Could not locate IFEQ after Graphs.reachableNodes");
        }

        // Walk forwards from ifeqPutEdge to find GOTO lAfterPut (right before putEdge label)
        JumpInsnNode gotoAfterCycleLog = null;
        for (AbstractInsnNode n = ifeqPutEdge.getNext(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.GOTO) {
                gotoAfterCycleLog = jin;
                break;
            }
        }
        if (gotoAfterCycleLog == null) {
            throw new IllegalStateException("Could not locate GOTO after cycle-forming log");
        }
        LabelNode lAfterPut = gotoAfterCycleLog.label;

        // Verify lAfterPut is followed by ALOAD 11, ASTORE 7 (prev = curr)
        AbstractInsnNode afterCursor = lAfterPut.getNext();
        while (afterCursor != null && (afterCursor instanceof LineNumberNode || afterCursor instanceof FrameNode)) {
            afterCursor = afterCursor.getNext();
        }
        if (!(afterCursor instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 11)) {
            throw new IllegalStateException("Expected ALOAD 11 at lAfterPut");
        }

        // 1. Remove everything strictly between astore11 and ifeqPutEdge (inclusive of ifeqPutEdge)
        AbstractInsnNode cur = astore11.getNext();
        while (cur != null && cur != ifeqPutEdge) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        // Replace ifeqPutEdge with: ALOAD 3, ALOAD 7, ALOAD 11, INVOKESTATIC helper, IFEQ lAfterPut
        InsnList callSeq = new InsnList();
        callSeq.add(new VarInsnNode(Opcodes.ALOAD, 3));
        callSeq.add(new VarInsnNode(Opcodes.ALOAD, 7));
        callSeq.add(new VarInsnNode(Opcodes.ALOAD, 11));
        callSeq.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        callSeq.add(new JumpInsnNode(Opcodes.IFEQ, lAfterPut));
        mn.instructions.insertBefore(ifeqPutEdge, callSeq);
        mn.instructions.remove(ifeqPutEdge);

        // 2. Remove the now-dead putEdge + catch(IllegalArgumentException) block strictly between
        //    gotoAfterCycleLog and lAfterPut, and remove the IllegalArgumentException TryCatchBlockNode.
        cur = gotoAfterCycleLog.getNext();
        while (cur != null && cur != lAfterPut) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        // Remove the GOTO lAfterPut too since it falls straight through into lAfterPut!
        mn.instructions.remove(gotoAfterCycleLog);

        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.removeIf(tcb -> "java/lang/IllegalArgumentException".equals(tcb.type));
        }

        // 3. Add the helper method
        cn.methods.add(buildHelperMethod());

        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        TreeMap<String, byte[]> entries = new TreeMap<>();
        HashMap<String, Boolean> storedFlags = new HashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (ze.isDirectory() || isSigEntry(name)) continue;
                byte[] payload = replacements.containsKey(name)
                        ? replacements.get(name)
                        : readAll(zf.getInputStream(ze));
                entries.put(name, payload);
                boolean isStored = ze.getMethod() == ZipEntry.STORED
                        || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"));
                storedFlags.put(name, isStored);
            }
        }

        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_biolith_fs_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchBiolithFeatureSorter <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(TARGET_CLASS);
            if (ze == null) {
                System.err.println("ERROR: Missing " + TARGET_CLASS + " in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze)) {
                raw = readAll(is);
            }
        }

        byte[] patched;
        try {
            patched = patchIndexer(raw, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [biolith-feature-sorter]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patched == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(TARGET_CLASS, patched);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + TARGET_CLASS + ")");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 worldgen speed patcher: O(V+E) same-step reachability + edge-dedup in Biolith ResilientPlacedFeatureIndexer."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Quark-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Quark-Suite-26.4.jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_biolith_fs_") as td:
        src = Path(td) / "PatchBiolithFeatureSorter.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchBiolithFeatureSorter", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
