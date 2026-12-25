#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x + GLSL patcher for Wave 3 Slice 27.

Covers four canonical JARs (gpucraft-2.0.6.jar audited 38/38 clean, untouched):
  1. DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar (5 bugs)
  2. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (24 Java fixes + 2 GLSL shaders)
  3. iris-neoforge-1.12.5+mc26.4.1.jar (25 fixes)
  4. Sodium-Suite-26.4.jar (3 outer fixes + 32 nested sodium-neoforge fixes, JiJ ZIP_STORED)

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS with explicit FrameNodes only.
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
import zlib
from pathlib import Path

from jar_tools import find_asm_classpath, find_jdk_bin, sha256_file, verify_zip_integrity

DEFAULT_JARS = {
    "seedgen": Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"),
    "dh": Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"),
    "iris": Path(r"C:\oalgocraft\_build\iris-staged\iris-neoforge-1.12.5+mc26.4.1.jar"),
    "sodium": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Sodium-Suite-26.4.jar"),
}

SODIUM_NESTED_JAR = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"
DH_SHADERS = (
    "assets/distanthorizons/shaders/ssao/blaze/frag.fsh",
    "assets/distanthorizons/shaders/ssao/gl/ao.frag",
)


def patch_dh_shader(data: bytes, name: str) -> tuple[bytes, bool]:
    text = data.decode("utf-8")
    crlf = "\r\n" in text
    norm = text.replace("\r\n", "\n")

    old_sky = "        if (sampleClipDepth >= 1.0 - EPSILON)\n"
    new_sky = "        if (uIsReverseZDepth ? sampleClipDepth <= EPSILON : sampleClipDepth >= 1.0 - EPSILON)\n"

    old_dist = "        float sampleDist = length(diff);\n        vec3 sampleNormal = diff / sampleDist;\n"
    new_dist = (
        "        float sampleDist = length(diff);\n"
        "        if (sampleDist <= EPSILON)\n"
        "        {\n"
        "            continue;\n"
        "        }\n"
        "        vec3 sampleNormal = diff / sampleDist;\n"
    )

    if new_sky in norm and new_dist in norm:
        return data, True
    if old_sky not in norm or old_dist not in norm:
        raise RuntimeError(f"Unexpected shader layout in {name}")
    out = norm.replace(old_sky, new_sky, 1).replace(old_dist, new_dist, 1)
    if crlf:
        out = out.replace("\n", "\r\n")
    return out.encode("utf-8"), False


JAVA_PATCHER_SRC = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchSlice27 {
    private static final String NESTED_SODIUM = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar";
    private static final int WRITER_FLAGS = ClassWriter.COMPUTE_MAXS;

    // ---------- Shared bytecode helpers ----------
    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static ClassNode readClassExpanded(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(WRITER_FLAGS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static MethodNode findMethodOrNull(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return true;
        }
        return false;
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return fn;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name);
    }

    private static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode n = list.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static boolean isMethodCall(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode m)) return false;
        if (op != -1 && m.getOpcode() != op) return false;
        if (owner != null && !owner.equals(m.owner)) return false;
        if (name != null && !name.equals(m.name)) return false;
        return desc == null || desc.equals(m.desc);
    }

    private static boolean isFieldInsn(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof FieldInsnNode f)) return false;
        if (op != -1 && f.getOpcode() != op) return false;
        if (owner != null && !owner.equals(f.owner)) return false;
        if (name != null && !name.equals(f.name)) return false;
        return desc == null || desc.equals(f.desc);
    }

    private static boolean containsCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (isMethodCall(n, -1, owner, name, null)) return true;
        }
        return false;
    }

    private static int maxLocal(MethodNode mn) {
        int m = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof VarInsnNode v) {
                int s = (v.getOpcode() == Opcodes.LLOAD || v.getOpcode() == Opcodes.DLOAD
                        || v.getOpcode() == Opcodes.LSTORE || v.getOpcode() == Opcodes.DSTORE) ? 2 : 1;
                m = Math.max(m, v.var + s);
            } else if (n instanceof IincInsnNode ii) {
                m = Math.max(m, ii.var + 1);
            }
        }
        int p = (mn.access & Opcodes.ACC_STATIC) == 0 ? 1 : 0;
        for (Type t : Type.getArgumentTypes(mn.desc)) p += t.getSize();
        return Math.max(m, p);
    }

    private static void pushInt(InsnList list, int val) {
        if (val >= -1 && val <= 5) list.add(new InsnNode(Opcodes.ICONST_0 + val));
        else if (val >= Byte.MIN_VALUE && val <= Byte.MAX_VALUE) list.add(new IntInsnNode(Opcodes.BIPUSH, val));
        else if (val >= Short.MIN_VALUE && val <= Short.MAX_VALUE) list.add(new IntInsnNode(Opcodes.SIPUSH, val));
        else list.add(new LdcInsnNode(val));
    }

    private static void addMethodRef(ClassNode cn, MethodNode mn) {
        if (!hasMethod(cn, mn.name, mn.desc)) cn.methods.add(mn);
    }

    private static void addInnerClassIfMissing(ClassNode cn, String name, String outer, String inner, int access) {
        for (InnerClassNode ic : cn.innerClasses) {
            if (ic.name.equals(name)) return;
        }
        cn.innerClasses.add(new InnerClassNode(name, outer, inner, access));
    }

    // ---------- ZIP deterministic rewrite ----------
    private static byte[] rewriteJarBytes(byte[] inputJar, Map<String, byte[]> replacements) throws IOException {
        Path tmpIn = Files.createTempFile("s27_in_", ".jar");
        Path tmpOut = Files.createTempFile("s27_out_", ".jar");
        try {
            Files.write(tmpIn, inputJar);
            rewriteJarFile(tmpIn, tmpOut, replacements);
            return Files.readAllBytes(tmpOut);
        } finally {
            Files.deleteIfExists(tmpIn);
            Files.deleteIfExists(tmpOut);
        }
    }

    private static void rewriteJarFile(Path inJar, Path outJar, Map<String, byte[]> replacements) throws IOException {
        Set<String> seen = new HashSet<>();
        try (ZipFile zf = new ZipFile(inJar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(outJar)))) {
            zos.setLevel(6);
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (!seen.add(name)) throw new IOException("Duplicate entry: " + name);
                byte[] data = replacements.get(name);
                if (data == null) {
                    try (InputStream in = zf.getInputStream(e)) {
                        data = in.readAllBytes();
                    }
                }
                ZipEntry out = new ZipEntry(name);
                if (e.getLastModifiedTime() != null) out.setLastModifiedTime(e.getLastModifiedTime());
                else out.setTime(e.getTime());
                if (e.isDirectory() || e.getMethod() == ZipEntry.STORED) {
                    out.setMethod(ZipEntry.STORED);
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                } else {
                    out.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(out);
                if (data.length > 0) zos.write(data);
                zos.closeEntry();
            }
        }
    }

    private static Map<String, byte[]> readEntries(ZipFile zf, Collection<String> names) throws IOException {
        Map<String, byte[]> out = new LinkedHashMap<>();
        for (String name : names) {
            ZipEntry ze = zf.getEntry(name);
            if (ze == null) throw new IllegalStateException("Missing JAR entry: " + name);
            try (InputStream in = zf.getInputStream(ze)) {
                out.put(name, in.readAllBytes());
            }
        }
        return out;
    }

    private static final class PatchResult {
        final Map<String, byte[]> updates = new LinkedHashMap<>();
        final List<String> pending = new ArrayList<>();
        int alreadyPatched = 0;

        void record(String entry, byte[] patchedBytes, boolean wasPatched) {
            if (wasPatched) {
                alreadyPatched++;
            } else {
                updates.put(entry, patchedBytes);
                pending.add(entry);
            }
        }
    }

    // =========================================================================
    // 1. DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar
    // =========================================================================
    private static PatchResult runSeedGen(ZipFile zf) throws IOException {
        PatchResult res = new PatchResult();
        String cGen = "mobius/seedrenderer/dh/SeedWorldGenerator.class";
        String cUnload = "mobius/seedrenderer/dh/WorldUnloadCleanup.class";
        String cClient = "mobius/seedrenderer/neoforge/SeedGenNeoForge$Client.class";
        String cTerrain = "mobius/seedrenderer/dh/ClientTerrain.class";
        String cWorldgen = "mobius/seedrenderer/dh/ClientWorldgen.class";
        Map<String, byte[]> m = readEntries(zf, List.of(cGen, cUnload, cClient, cTerrain, cWorldgen));

        // 1a. SeedWorldGenerator: remove double IN_FLIGHT decrement + add oalgo$clearSeenPositions()
        {
            ClassNode cn = readClass(m.get(cGen));
            boolean hasClear = hasMethod(cn, "oalgo$clearSeenPositions", "()V");
            MethodNode gen = findMethod(cn, "generate",
                "(IIIIBLcom/seibel/distanthorizons/api/objects/data/IDhApiFullDataSource;Ljava/util/function/Consumer;)V");
            boolean doubleDecFixed = true;
            AbstractInsnNode callSuppress = null;
            for (AbstractInsnNode n : gen.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESTATIC, null, "shouldSuppressGenerateError", null)) {
                    callSuppress = n;
                    AbstractInsnNode j = nextReal(n);
                    if (j != null && j.getOpcode() == Opcodes.IFEQ) {
                        AbstractInsnNode a1 = nextReal(j);
                        AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                        AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                        AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null;
                        if (isFieldInsn(a1, Opcodes.GETSTATIC, cn.name, "IN_FLIGHT", "Ljava/util/concurrent/atomic/AtomicInteger;")
                                && isMethodCall(a2, Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "decrementAndGet", "()I")
                                && a3 != null && a3.getOpcode() == Opcodes.POP
                                && a4 != null && a4.getOpcode() == Opcodes.RETURN) {
                            doubleDecFixed = false;
                            gen.instructions.remove(a1);
                            gen.instructions.remove(a2);
                            gen.instructions.remove(a3);
                        }
                    }
                    break;
                }
            }
            if (callSuppress == null) throw new IllegalStateException("shouldSuppressGenerateError call not found");
            if (!hasClear) {
                MethodNode clr = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearSeenPositions", "()V", null, null);
                LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lDone = new LabelNode();
                InsnList il = clr.instructions;
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SEEN_POSITIONS", "Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ASTORE, 0));
                il.add(new InsnNode(Opcodes.MONITORENTER));
                il.add(lTry);
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SEEN_POSITIONS", "Lit/unimi/dsi/fastutil/longs/LongOpenHashSet;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/LongOpenHashSet", "clear", "()V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.MONITOREXIT));
                il.add(lEnd);
                il.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                il.add(lCatch);
                il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.MONITOREXIT));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.ATHROW));
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
                clr.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
                clr.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lCatch, lCatch, null));
                // Clean handler: monitor exit spans catch too so sync verifier happy -> widen handler? Keep standard javac shape:
                clr.tryCatchBlocks.clear();
                LabelNode lHStart = new LabelNode(), lHEnd = new LabelNode();
                il.insert(lCatch, lHStart);
                il.insertBefore(lDone, lHEnd);
                clr.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
                clr.tryCatchBlocks.add(new TryCatchBlockNode(lHStart, lHEnd, lCatch, null));
                cn.methods.add(clr);
            }
            boolean done = doubleDecFixed && hasClear;
            res.record(cGen, done ? null : writeClass(cn), done);
        }

        // 1b. WorldUnloadCleanup.onWorldUnload -> call oalgo$clearSeenPositions()
        {
            ClassNode cn = readClass(m.get(cUnload));
            MethodNode mn = findMethod(cn, "onWorldUnload", null);
            boolean done = containsCall(mn, "mobius/seedrenderer/dh/SeedWorldGenerator", "oalgo$clearSeenPositions");
            if (!done) {
                mn.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "mobius/seedrenderer/dh/SeedWorldGenerator", "oalgo$clearSeenPositions", "()V", false));
            }
            res.record(cUnload, done ? null : writeClass(cn), done);
        }

        // 1c. SeedGenNeoForge$Client -> register ClientPlayerNetworkEvent$LoggingOut
        {
            ClassNode cn = readClass(m.get(cClient));
            String evOut = "net/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut";
            String onLogoutDesc = "(L" + evOut + ";)V";
            boolean done = hasMethod(cn, "oalgo$onLogout", onLogoutDesc);
            if (!done) {
                addInnerClassIfMissing(cn, evOut, "net/neoforged/neoforge/client/event/ClientPlayerNetworkEvent", "LoggingOut", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC);
                MethodNode onLogout = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$onLogout", onLogoutDesc, null, null);
                onLogout.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mobius/seedrenderer/dh/ClientTerrain", "forget", "()V", false));
                onLogout.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mobius/seedrenderer/net/SeedSharing", "forget", "()V", false));
                onLogout.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(onLogout);

                MethodNode ctor = findMethod(cn, "<init>", "(Lnet/neoforged/bus/api/IEventBus;)V");
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : ctor.instructions) {
                    if (n.getOpcode() == Opcodes.RETURN) ret = n;
                }
                if (ret == null) throw new IllegalStateException("No RETURN in SeedGenNeoForge$Client.<init>");
                Handle bsm = new Handle(Opcodes.H_INVOKESTATIC,
                    "java/lang/invoke/LambdaMetafactory", "metafactory",
                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                    false);
                Handle impl = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$onLogout", onLogoutDesc, false);
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
                add.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;", bsm,
                    Type.getType("(Ljava/lang/Object;)V"), impl, Type.getType(onLogoutDesc)));
                add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "addListener", "(Ljava/util/function/Consumer;)V", true));
                ctor.instructions.insertBefore(ret, add);
            }
            res.record(cClient, done ? null : writeClass(cn), done);
        }

        // 1d. ClientTerrain.levelWrapperFor() -> match current Minecraft ClientLevel
        {
            ClassNode cn = readClass(m.get(cTerrain));
            MethodNode mn = findMethod(cn, "levelWrapperFor", "()Lcom/seibel/distanthorizons/api/interfaces/world/IDhApiLevelWrapper;");
            boolean done = containsCall(mn, "com/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper", "getWrappedMcObject");
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lNull = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/core/api/internal/SharedApi", "tryGetDhClientWorld", "()Lcom/seibel/distanthorizons/core/world/IDhClientWorld;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/seibel/distanthorizons/core/world/IDhClientWorld", "getAllLoadedLevels", "()Ljava/lang/Iterable;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{
                    "net/minecraft/client/multiplayer/ClientLevel",
                    "com/seibel/distanthorizons/core/world/IDhClientWorld",
                    "java/util/Iterator"}, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/seibel/distanthorizons/core/level/IDhLevel"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/seibel/distanthorizons/core/level/DhClientLevel"));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/seibel/distanthorizons/core/level/DhClientLevel"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/level/DhClientLevel", "getClientLevelWrapper", "()Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/seibel/distanthorizons/core/wrapperInterfaces/world/IClientLevelWrapper", "getWrappedMcObject", "()Ljava/lang/Object;", true));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNext);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lNull);
                il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
            res.record(cTerrain, done ? null : writeClass(cn), done);
        }

        // 1e. ClientWorldgen.openDataPack -> close FileSystem zip when root == null
        {
            ClassNode cn = readClass(m.get(cWorldgen));
            MethodNode mn = findMethod(cn, "openDataPack", null);
            boolean done = containsCall(mn, "java/nio/file/FileSystem", "close");
            if (!done) {
                int zipVar = -1;
                AbstractInsnNode insertBefore = null;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "java/nio/file/FileSystems", "newFileSystem", "(Ljava/nio/file/Path;)Ljava/nio/file/FileSystem;")) {
                        AbstractInsnNode st = nextReal(n);
                        if (st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) zipVar = v.var;
                    }
                    if (zipVar != -1 && n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("has no data folder")) {
                        // walk back to getstatic LOGGER
                        AbstractInsnNode back = n;
                        while (back != null && !(back.getOpcode() == Opcodes.GETSTATIC)) back = back.getPrevious();
                        if (back != null) {
                            insertBefore = back;
                            break;
                        }
                    }
                }
                if (zipVar == -1 || insertBefore == null) throw new IllegalStateException("ClientWorldgen.openDataPack zip/warn pattern not found");
                InsnList cl = new InsnList();
                cl.add(new VarInsnNode(Opcodes.ALOAD, zipVar));
                cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/file/FileSystem", "close", "()V", false));
                mn.instructions.insertBefore(insertBefore, cl);
            }
            res.record(cWorldgen, done ? null : writeClass(cn), done);
        }
        return res;
    }

    // =========================================================================
    // 2. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
    // =========================================================================
    private static PatchResult runDh(ZipFile zf) throws IOException {
        PatchResult res = new PatchResult();
        String cStep = "com/seibel/distanthorizons/common/wrappers/worldGeneration/step/StepStructureStart.class";
        String cSfm = "com/seibel/distanthorizons/common/wrappers/worldGeneration/mimicObject/WorldGenStructFeatManager.class";
        String cWgr = "com/seibel/distanthorizons/common/wrappers/worldGeneration/mimicObject/DhLitWorldGenRegion.class";
        String cUbo = "com/seibel/distanthorizons/common/render/blaze/wrappers/uniform/BlazeUniformBufferWrapper.class";
        String cMat = "com/seibel/distanthorizons/api/objects/math/DhApiMat4f.class";
        String cDhMat = "com/seibel/distanthorizons/core/util/math/DhMat4f.class";
        String cRfs = "com/seibel/distanthorizons/common/wrappers/worldGeneration/mimicObject/RegionFileStorageExternalCache.class";
        String cNetQ = "com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue.class";
        String cFogNeo = "com/seibel/distanthorizons/neoforge/mixins/client/MixinFogRenderer.class";
        String cFogFab = "com/seibel/distanthorizons/fabric/mixins/client/MixinFogRenderer.class";
        String cIntGen = "com/seibel/distanthorizons/common/wrappers/worldGeneration/DhInternalServerGenerator.class";
        String cTrk = "com/seibel/distanthorizons/core/network/messages/AbstractTrackableMessage.class";
        String cWgQ = "com/seibel/distanthorizons/core/generation/queues/WorldGenerationQueue.class";
        String cQib = "com/seibel/distanthorizons/common/render/openGl/glObject/buffer/GlQuadIndexBuffer.class";
        String cGlFog = "com/seibel/distanthorizons/common/render/openGl/postProcessing/fog/GlDhFogShader.class";
        String cSender = "com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayloadSender.class";
        String cSess = "com/seibel/distanthorizons/core/network/session/NetworkSession.class";
        String cLodReq = "com/seibel/distanthorizons/core/generation/queues/LodRequestModule.class";
        String cBeacon = "com/seibel/distanthorizons/core/render/renderer/BeaconRenderHandler.class";
        String cBiome = "com/seibel/distanthorizons/common/wrappers/block/BiomeWrapper.class";
        String cRough = "com/seibel/distanthorizons/common/wrappers/worldGeneration/DhRoughSurfaceGenerator.class";
        String cNbt = "com/seibel/distanthorizons/common/wrappers/worldGeneration/chunkFileHandling/ChunkCompoundTagParser.class";
        String cGuiBtn = "com/seibel/distanthorizons/common/wrappers/gui/classicConfig/ClassicConfigGUI$DhButtonEntry.class";
        String cCfgScr = "com/seibel/distanthorizons/common/wrappers/gui/classicConfig/DhConfigScreen.class";
        String cSrvLvl = "com/seibel/distanthorizons/core/level/AbstractDhServerLevel.class";
        Map<String, byte[]> m = readEntries(zf, List.of(
            cStep, cSfm, cWgr, cUbo, cMat, cDhMat, cRfs, cNetQ, cFogNeo, cFogFab,
            cIntGen, cTrk, cWgQ, cQib, cGlFog, cSender, cSess, cLodReq, cBeacon,
            cBiome, cRough, cNbt, cGuiBtn, cCfgScr, cSrvLvl
        ));

        // 2a. StepStructureStart.generateGroup: try/finally around STRUCTURE_PLACEMENT_LOCK.unlock()
        {
            ClassNode cn = readClass(m.get(cStep));
            MethodNode mn = findMethod(cn, "generateGroup", null);
            boolean done = false;
            AbstractInsnNode lockCall = null, unlockCall = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "lock", "()V")) lockCall = n;
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V")) unlockCall = n;
            }
            if (lockCall == null || unlockCall == null) throw new IllegalStateException("StepStructureStart lock/unlock missing");
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if (tcb.type == null) { done = true; break; }
            }
            if (!done) {
                int tmpEx = maxLocal(mn);
                LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lHandler = new LabelNode();
                AbstractInsnNode prevUnlock = prevReal(unlockCall); // getstatic STRUCTURE_PLACEMENT_LOCK
                mn.instructions.insert(lockCall, lStart);
                mn.instructions.insertBefore(prevUnlock, lEnd);
                InsnList fin = new InsnList();
                LabelNode lAfter = new LabelNode();
                fin.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
                fin.add(lHandler);
                fin.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
                fin.add(new VarInsnNode(Opcodes.ASTORE, tmpEx));
                fin.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "STRUCTURE_PLACEMENT_LOCK", "Ljava/util/concurrent/locks/ReentrantLock;"));
                fin.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
                fin.add(new VarInsnNode(Opcodes.ALOAD, tmpEx));
                fin.add(new InsnNode(Opcodes.ATHROW));
                fin.add(lAfter);
                fin.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insert(unlockCall, fin);
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lHandler, null));
            }
            res.record(cStep, done ? null : writeClass(cn), done);
        }

        // 2b. WorldGenStructFeatManager: assign this.structureCheck + return Collections.emptyMap()
        {
            ClassNode cn = readClass(m.get(cSfm));
            MethodNode ctor = findMethod(cn, "<init>", null);
            boolean ctorDone = false;
            for (AbstractInsnNode n : ctor.instructions) {
                if (isFieldInsn(n, Opcodes.PUTFIELD, cn.name, "structureCheck", null)) ctorDone = true;
            }
            if (!ctorDone) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : ctor.instructions) if (n.getOpcode() == Opcodes.RETURN) ret = n;
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                add.add(new VarInsnNode(Opcodes.ALOAD, 3));
                add.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "structureCheck", "Lnet/minecraft/world/level/levelgen/structure/StructureCheck;"));
                ctor.instructions.insertBefore(ret, add);
            }
            MethodNode getAll = findMethod(cn, "getAllStructuresAt", null);
            boolean mapDone = containsCall(getAll, "java/util/Collections", "emptyMap");
            if (!mapDone) {
                boolean replaced = false;
                for (AbstractInsnNode n : getAll.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "java/util/stream/Stream", "empty", "()Ljava/util/stream/Stream;")) {
                        AbstractInsnNode next = nextReal(n);
                        if (next instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/util/Map".equals(ti.desc)) {
                            getAll.instructions.remove(next);
                        }
                        getAll.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
                        replaced = true;
                        break;
                    }
                }
                if (!replaced) throw new IllegalStateException("WorldGenStructFeatManager Stream.empty not found");
            }
            boolean done = ctorDone && mapDone;
            res.record(cSfm, done ? null : writeClass(cn), done);
        }

        // 2c. DhLitWorldGenRegion: server-safe biomeBlendRadius + lock 4-arg getChunk
        {
            ClassNode cn = readClass(m.get(cWgr));
            boolean helperDone = hasMethod(cn, "oalgo$getBiomeBlendRadius", "()I");
            if (!helperDone) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getBiomeBlendRadius", "()I", null, null);
                LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
                InsnList il = h.instructions;
                il.add(lTry);
                il.add(new LdcInsnNode("net.minecraft.client.Minecraft"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("getInstance"));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                LabelNode lZero = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("options"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
                il.add(new LdcInsnNode("biomeBlendRadius"));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
                il.add(new LdcInsnNode("get"));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                il.add(lEnd);
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lZero);
                il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lCatch);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                h.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
                cn.methods.add(h);

                MethodNode calc = findMethod(cn, "calculateBlockTint", null);
                AbstractInsnNode start = null, end = null;
                for (AbstractInsnNode n : calc.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", null)) start = n;
                    if (start != null && isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I")) { end = n; break; }
                }
                if (start == null || end == null) throw new IllegalStateException("calculateBlockTint Minecraft call not found");
                AbstractInsnNode cur = start;
                while (cur != end) {
                    AbstractInsnNode nx = cur.getNext();
                    calc.instructions.remove(cur);
                    cur = nx;
                }
                calc.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBiomeBlendRadius", "()I", false));
            }
            MethodNode gc4 = findMethod(cn, "getChunk", "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;");
            boolean lockDone = containsCall(gc4, "java/util/concurrent/locks/ReentrantLock", "lock");
            if (!lockDone) {
                gc4.instructions.clear();
                gc4.tryCatchBlocks.clear();
                gc4.localVariables = null;
                LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lNotLevel = new LabelNode();
                InsnList il = gc4.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "getChunkLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "lock", "()V", false));
                il.add(lTry);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "getChunkAccess", "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/chunk/LevelChunk"));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lNotLevel));
                il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/level/chunk/ImposterProtoChunk"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/chunk/LevelChunk"));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/chunk/ImposterProtoChunk", "<init>", "(Lnet/minecraft/world/level/chunk/LevelChunk;)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(lNotLevel);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/world/level/chunk/ChunkAccess"}, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "getChunkLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
                il.add(lEnd);
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lCatch);
                il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/chunk/status/ChunkStatus", Opcodes.INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "getChunkLock", "Ljava/util/concurrent/locks/ReentrantLock;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new InsnNode(Opcodes.ATHROW));
                gc4.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
            }
            boolean done = helperDone && lockDone;
            res.record(cWgr, done ? null : writeClass(cn), done);
        }

        // 2d. BlazeUniformBufferWrapper.recreateCpuBuffer: flip cpuBuffer before temp.put and temp.flip()
        {
            ClassNode cn = readClass(m.get(cUbo));
            MethodNode mn = findMethod(cn, "recreateCpuBuffer", "()V");
            boolean done = containsCall(mn, "java/nio/ByteBuffer", "flip");
            if (!done) {
                AbstractInsnNode putCpu = null, posZero = null;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "put", "(Ljava/nio/ByteBuffer;)Ljava/nio/ByteBuffer;")) {
                        if (putCpu == null) putCpu = n;
                    } else if (putCpu != null && posZero == null && n.getOpcode() == Opcodes.ICONST_0) {
                        AbstractInsnNode nx = nextReal(n);
                        if (isMethodCall(nx, Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "position", "(I)Ljava/nio/ByteBuffer;")) {
                            posZero = nx;
                            break;
                        }
                    }
                }
                if (putCpu == null || posZero == null) throw new IllegalStateException("BlazeUniformBufferWrapper pattern not found");
                InsnList pre = new InsnList();
                pre.add(new InsnNode(Opcodes.DUP));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/Buffer;", false));
                pre.add(new InsnNode(Opcodes.POP));
                mn.instructions.insertBefore(putCpu, pre);
                AbstractInsnNode ic0 = prevReal(posZero);
                mn.instructions.remove(ic0);
                mn.instructions.set(posZero, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/Buffer;", false));
            }
            res.record(cUbo, done ? null : writeClass(cn), done);
        }

        // 2e. DhApiMat4f.canInvert + invert (non-mutating canInvert; 1.0F / det) + DhMat4f.IDENTITY
        {
            ClassNode cn = readClass(m.get(cMat));
            MethodNode canInv = findMethod(cn, "canInvert", "()Z");
            boolean canDone = containsCall(canInv, cn.name, "<init>");
            if (!canDone) {
                canInv.instructions.clear();
                canInv.tryCatchBlocks.clear();
                canInv.localVariables = null;
                LabelNode lFalse = new LabelNode();
                InsnList il = canInv.instructions;
                il.add(new TypeInsnNode(Opcodes.NEW, cn.name));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(L" + cn.name + ";)V", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "adjudicateAndDet", "()F", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false));
                il.add(new LdcInsnNode(1.0E-6F));
                il.add(new InsnNode(Opcodes.FCMPL));
                il.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lFalse);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
            }
            MethodNode inv = findMethod(cn, "invert", "()V");
            boolean invDone = containsCall(inv, cn.name, "<init>");
            if (!invDone) {
                inv.instructions.clear();
                inv.tryCatchBlocks.clear();
                inv.localVariables = null;
                LabelNode lRet = new LabelNode();
                InsnList il = inv.instructions;
                il.add(new TypeInsnNode(Opcodes.NEW, cn.name));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(L" + cn.name + ";)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "adjudicateAndDet", "()F", false));
                il.add(new VarInsnNode(Opcodes.FSTORE, 2));
                il.add(new VarInsnNode(Opcodes.FLOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false));
                il.add(new LdcInsnNode(1.0E-6F));
                il.add(new InsnNode(Opcodes.FCMPL));
                il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.FCONST_1));
                il.add(new VarInsnNode(Opcodes.FLOAD, 2));
                il.add(new InsnNode(Opcodes.FDIV));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "multiply", "(F)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "set", "(L" + cn.name + ";)V", false));
                il.add(lRet);
                il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{cn.name, Opcodes.FLOAT}, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            boolean done = canDone && invDone;
            res.record(cMat, done ? null : writeClass(cn), done);
        }
        {
            ClassNode cn = readClass(m.get(cDhMat));
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            boolean done = containsCall(clinit, "com/seibel/distanthorizons/api/objects/math/DhApiMat4f", "setIdentity");
            if (!done) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : clinit.instructions) if (n.getOpcode() == Opcodes.RETURN) ret = n;
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "IDENTITY", "Lcom/seibel/distanthorizons/api/objects/math/DhApiMat4f;"));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/api/objects/math/DhApiMat4f", "setIdentity", "()V", false));
                clinit.instructions.insertBefore(ret, add);
            }
            res.record(cDhMat, done ? null : writeClass(cn), done);
        }

        // 2f. RegionFileStorageExternalCache.getRegionFile: null-check Optional<RegionFile> + sync regionFileCache + null-check poll()
        {
            ClassNode cn = readClass(m.get(cRfs));
            MethodNode mn = findMethod(cn, "getRegionFile", null);
            boolean done = hasMethod(cn, "oalgo$cacheGetOrAdd", "(JLnet/minecraft/world/level/chunk/storage/RegionFile;)Lnet/minecraft/world/level/chunk/storage/RegionFile;")
                        || containsCall(mn, cn.name, "oalgo$unwrapOptional");
            if (!done) {
                // Static helpers keep stackmaps tiny and clean
                MethodNode unw = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$unwrapOptional", "(Ljava/util/Optional;)Lnet/minecraft/world/level/chunk/storage/RegionFile;", null, null);
                LabelNode lN = new LabelNode();
                unw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                unw.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lN));
                unw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                unw.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                unw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                unw.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/chunk/storage/RegionFile"));
                unw.instructions.add(new InsnNode(Opcodes.ARETURN));
                unw.instructions.add(lN);
                unw.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                unw.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                unw.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(unw);

                // Replace optionalRegionFile.orElse(null) -> oalgo$unwrapOptional(optionalRegionFile)
                boolean replacedOpt = false;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
                        AbstractInsnNode prev = prevReal(n);
                        if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                            mn.instructions.remove(prev);
                            mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$unwrapOptional",
                                "(Ljava/util/Optional;)Lnet/minecraft/world/level/chunk/storage/RegionFile;", false));
                            replacedOpt = true;
                            break;
                        }
                    }
                }
                if (!replacedOpt) throw new IllegalStateException("RegionFileStorageExternalCache Optional.orElse not found");

                // Add synchronized helper for cache eviction poll().file.close()
                MethodNode evict = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$evictCache", "()V", null, new String[]{"java/io/IOException"});
                LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lNull = new LabelNode(), lTry = new LabelNode(), lTEnd = new LabelNode(), lCatch = new LabelNode(), lAfter = new LabelNode(), lHStart = new LabelNode(), lHEnd = new LabelNode();
                InsnList el = evict.instructions;
                el.add(new VarInsnNode(Opcodes.ALOAD, 0));
                el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regionFileCache", "Ljava/util/concurrent/ConcurrentLinkedQueue;"));
                el.add(new InsnNode(Opcodes.DUP));
                el.add(new VarInsnNode(Opcodes.ASTORE, 1));
                el.add(new InsnNode(Opcodes.MONITORENTER));
                el.add(lTry);
                el.add(lStart);
                el.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
                el.add(new VarInsnNode(Opcodes.ALOAD, 0));
                el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regionFileCache", "Ljava/util/concurrent/ConcurrentLinkedQueue;"));
                el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedQueue", "size", "()I", false));
                el.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                el.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lEnd));
                el.add(new VarInsnNode(Opcodes.ALOAD, 0));
                el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regionFileCache", "Ljava/util/concurrent/ConcurrentLinkedQueue;"));
                el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedQueue", "poll", "()Ljava/lang/Object;", false));
                el.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name + "$RegionFileCache"));
                el.add(new VarInsnNode(Opcodes.ASTORE, 2));
                el.add(new VarInsnNode(Opcodes.ALOAD, 2));
                el.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
                el.add(new VarInsnNode(Opcodes.ALOAD, 2));
                el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$RegionFileCache", "file", "Lnet/minecraft/world/level/chunk/storage/RegionFile;"));
                el.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                el.add(new VarInsnNode(Opcodes.ALOAD, 2));
                el.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$RegionFileCache", "file", "Lnet/minecraft/world/level/chunk/storage/RegionFile;"));
                el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/storage/RegionFile", "close", "()V", false));
                el.add(lNull);
                el.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                el.add(new JumpInsnNode(Opcodes.GOTO, lStart));
                el.add(lEnd);
                el.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                el.add(new VarInsnNode(Opcodes.ALOAD, 1));
                el.add(new InsnNode(Opcodes.MONITOREXIT));
                el.add(lTEnd);
                el.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
                el.add(lCatch);
                el.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
                el.add(lHStart);
                el.add(new VarInsnNode(Opcodes.ASTORE, 3));
                el.add(new VarInsnNode(Opcodes.ALOAD, 1));
                el.add(new InsnNode(Opcodes.MONITOREXIT));
                el.add(new VarInsnNode(Opcodes.ALOAD, 3));
                el.add(new InsnNode(Opcodes.ATHROW));
                el.add(lHEnd);
                el.add(lAfter);
                el.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                el.add(new InsnNode(Opcodes.RETURN));
                evict.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTEnd, lCatch, null));
                evict.tryCatchBlocks.add(new TryCatchBlockNode(lHStart, lHEnd, lCatch, null));
                cn.methods.add(evict);

                // Replace the poll().file.close() sequence in getRegionFile
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedQueue", "poll", "()Ljava/lang/Object;")) {
                        AbstractInsnNode c1 = nextReal(n);
                        AbstractInsnNode c2 = c1 != null ? nextReal(c1) : null;
                        AbstractInsnNode c3 = c2 != null ? nextReal(c2) : null;
                        if (c1 instanceof TypeInsnNode && isFieldInsn(c2, Opcodes.GETFIELD, null, "file", null)
                                && isMethodCall(c3, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/storage/RegionFile", "close", "()V")) {
                            mn.instructions.remove(c1);
                            mn.instructions.remove(c2);
                            mn.instructions.remove(c3);
                            AbstractInsnNode p1 = prevReal(n); // getfield regionFileCache
                            mn.instructions.remove(p1);
                            mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$evictCache", "()V", false));
                            break;
                        }
                    }
                }
            }
            res.record(cRfs, done ? null : writeClass(cn), done);
        }

        // 2g. AbstractFullDataNetworkRequestQueue: null executor permit leak + sleep in close loop + null requestResult
        {
            ClassNode cn = readClass(m.get(cNetQ));
            boolean sleepAdded = hasMethod(cn, "oalgo$sleepBrief", "()V");
            if (!sleepAdded) {
                MethodNode sl = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sleepBrief", "()V", null, null);
                LabelNode lT = new LabelNode(), lE = new LabelNode(), lC = new LabelNode(), lD = new LabelNode();
                InsnList il = sl.instructions;
                il.add(lT);
                il.add(new LdcInsnNode(10L));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
                il.add(lE);
                il.add(new JumpInsnNode(Opcodes.GOTO, lD));
                il.add(lC);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/InterruptedException"}));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
                il.add(lD);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
                sl.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, "java/lang/InterruptedException"));
                cn.methods.add(sl);

                // In sendNextRequest: handle null networkCompressionExecutor by cancelling + releasing permit
                MethodNode snr = findMethod(cn, "sendNextRequest", null);
                AbstractInsnNode callExec = null;
                for (AbstractInsnNode n : snr.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/core/util/threading/ThreadPoolUtil", "getNetworkCompressionExecutor", null)) {
                        callExec = n;
                        break;
                    }
                }
                if (callExec == null) throw new IllegalStateException("getNetworkCompressionExecutor not found");
                // Pattern: callExec, astore E, aload E, ifnonnull L_HAVE_EXEC, return
                AbstractInsnNode storeE = nextReal(callExec);
                AbstractInsnNode loadE = nextReal(storeE);
                AbstractInsnNode ifNonNull = nextReal(loadE);
                AbstractInsnNode retInsn = nextReal(ifNonNull);
                if (ifNonNull instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNONNULL
                        && retInsn != null && retInsn.getOpcode() == Opcodes.RETURN) {
                    int taskVar = -1, futVar = -1;
                    for (AbstractInsnNode p = callExec; p != null; p = p.getPrevious()) {
                        if (isFieldInsn(p, Opcodes.PUTFIELD, cn.name + "$NetRequestTask", "networkDataSourceFuture", null)) {
                            AbstractInsnNode pf = prevReal(p);
                            AbstractInsnNode pt = pf != null ? prevReal(pf) : null;
                            if (pf instanceof VarInsnNode vf && pt instanceof VarInsnNode vt) {
                                futVar = vf.var;
                                taskVar = vt.var;
                            }
                            break;
                        }
                    }
                    if (taskVar == -1 || futVar == -1) throw new IllegalStateException("NetRequestTask vars not found");
                    InsnList fix = new InsnList();
                    fix.add(new VarInsnNode(Opcodes.ALOAD, futVar));
                    fix.add(new InsnNode(Opcodes.ICONST_0));
                    fix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "cancel", "(Z)Z", false));
                    fix.add(new InsnNode(Opcodes.POP));
                    fix.add(new VarInsnNode(Opcodes.ALOAD, taskVar));
                    fix.add(new InsnNode(Opcodes.ACONST_NULL));
                    fix.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$NetRequestTask", "networkDataSourceFuture", "Ljava/util/concurrent/CompletableFuture;"));
                    fix.add(new VarInsnNode(Opcodes.ALOAD, taskVar));
                    fix.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$NetRequestTask", "future", "Ljava/util/concurrent/CompletableFuture;"));
                    fix.add(new InsnNode(Opcodes.ICONST_0));
                    fix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "cancel", "(Z)Z", false));
                    fix.add(new InsnNode(Opcodes.POP));
                    fix.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    fix.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pendingTasksSemaphore", "Ljava/util/concurrent/Semaphore;"));
                    fix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/Semaphore", "release", "()V", false));
                    snr.instructions.insertBefore(retInsn, fix);
                } else {
                    throw new IllegalStateException("sendNextRequest ifnonnull/return pattern mismatch");
                }

                // In lambda$startClosingAsync$0: sleep 10ms before looping back when tryAcquire fails
                MethodNode closeLam = findMethod(cn, "lambda$startClosingAsync$0", "(Z)V");
                boolean insertedSleep = false;
                for (AbstractInsnNode n : closeLam.instructions) {
                    if (n instanceof JumpInsnNode jmp2 && jmp2.getOpcode() == Opcodes.IFLT) {
                        AbstractInsnNode prev = prevReal(n);
                        if (prev != null && prev.getOpcode() == Opcodes.LCMP) {
                            LabelNode lNoSleep = new LabelNode();
                            InsnList rep = new InsnList();
                            rep.add(new JumpInsnNode(Opcodes.IFGE, lNoSleep));
                            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$sleepBrief", "()V", false));
                            rep.add(new JumpInsnNode(Opcodes.GOTO, jmp2.label));
                            rep.add(lNoSleep);
                            rep.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                            closeLam.instructions.insert(n, rep);
                            closeLam.instructions.remove(n);
                            insertedSleep = true;
                            break;
                        }
                    }
                }
                if (!insertedSleep) throw new IllegalStateException("lambda$startClosingAsync$0 loop jump not found");

                // In lambda$submitRequest$1: guard requestResult != null before reading .state
                MethodNode subLam = findMethod(cn, "lambda$submitRequest$1", null);
                AbstractInsnNode retLabel = null;
                for (AbstractInsnNode n : subLam.instructions) {
                    if (n.getOpcode() == Opcodes.RETURN) retLabel = n;
                }
                LabelNode lRet = new LabelNode();
                if (retLabel != null) subLam.instructions.insertBefore(retLabel, lRet);
                for (AbstractInsnNode n : subLam.instructions) {
                    if (isFieldInsn(n, Opcodes.GETFIELD, "com/seibel/distanthorizons/core/generation/tasks/DataSourceRetrievalResult", "state", null)) {
                        // Look back for getstatic $SwitchMap... (2 insns before)
                        AbstractInsnNode aload2 = prevReal(n);
                        AbstractInsnNode gstat = aload2 != null ? prevReal(aload2) : null;
                        if (gstat != null && gstat.getOpcode() == Opcodes.GETSTATIC) {
                            InsnList chk = new InsnList();
                            chk.add(new VarInsnNode(Opcodes.ALOAD, 2));
                            chk.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                            subLam.instructions.insertBefore(gstat, chk);
                            break;
                        }
                    }
                }
            }
            res.record(cNetQ, sleepAdded ? null : writeClass(cn), sleepAdded);
        }

        // 2h. MixinFogRenderer (neoforge + fabric): goto 47 -> return so cancelFog() actually cancels fog
        for (String cFog : new String[]{cFogNeo, cFogFab}) {
            ClassNode cn = readClass(m.get(cFog));
            MethodNode mn = findMethod(cn, "onSetRenderDistanceEnd", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isFieldInsn(n, Opcodes.PUTFIELD, "com/seibel/distanthorizons/core/api/internal/rendering/DhRenderState", "vanillaFogEnabled", "Z")) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == Opcodes.GOTO) {
                        mn.instructions.set(nx, new InsnNode(Opcodes.RETURN));
                        done = false;
                        break;
                    }
                }
            }
            res.record(cFog, done ? null : writeClass(cn), done);
        }

        // 2i. DhInternalServerGenerator.close(): cancel chunkSaveIgnoreTimer
        {
            ClassNode cn = readClass(m.get(cIntGen));
            MethodNode mn = findMethod(cn, "close", "()V");
            boolean done = containsCall(mn, "java/util/Timer", "cancel");
            if (!done) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunkSaveIgnoreTimer", "Ljava/util/Timer;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Timer", "cancel", "()V", false));
                mn.instructions.insert(il);
            }
            res.record(cIntGen, done ? null : writeClass(cn), done);
        }

        // 2j. AbstractTrackableMessage: avoid 1<<31 sign-extension & readInt sign-extension
        {
            ClassNode cn = readClass(m.get(cTrk));
            MethodNode init = findMethod(cn, "<init>", "()V");
            MethodNode dec = findMethod(cn, "decode", "(Lio/netty/buffer/ByteBuf;)V");
            boolean hasLdc = false, hasFullFrame = false;
            for (AbstractInsnNode n : init.instructions) {
                if (n instanceof LdcInsnNode ldc && Long.valueOf(0x7FFFFFFFL).equals(ldc.cst)) hasLdc = true;
                if (n instanceof FrameNode fn && (fn.type == Opcodes.F_FULL || fn.type == Opcodes.F_NEW)
                        && fn.local != null && fn.local.size() == 3 && cn.name.equals(fn.local.get(0))) {
                    hasFullFrame = true;
                }
            }
            boolean initDone = hasLdc && hasFullFrame, decDone = containsCall(dec, "java/lang/Integer", "toUnsignedLong");
            if (!initDone) {
                // Rewrite `<init>` cleanly: var1=SharedApi.getEnvironment(); long id = Integer.toUnsignedLong(LAST_MESSAGE_ID_REF.getAndIncrement()) & 0x7FFFFFFFL;
                // if (var1 == SERVER_ONLY) id |= 0x80000000L; this.futureId = id;
                init.instructions.clear();
                init.tryCatchBlocks.clear();
                init.localVariables = null;
                LabelNode lDone = new LabelNode();
                InsnList il = init.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/seibel/distanthorizons/core/network/messages/AbstractNetworkMessage", "<init>", "()V", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/core/api/internal/SharedApi", "getEnvironment", "()Lcom/seibel/distanthorizons/core/world/EWorldEnvironment;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LAST_MESSAGE_ID_REF", "Ljava/util/concurrent/atomic/AtomicInteger;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "getAndIncrement", "()I", false));
                il.add(new InsnNode(Opcodes.I2L));
                il.add(new LdcInsnNode(0x7FFFFFFFL));
                il.add(new InsnNode(Opcodes.LAND));
                il.add(new VarInsnNode(Opcodes.LSTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/seibel/distanthorizons/core/world/EWorldEnvironment", "SERVER_ONLY", "Lcom/seibel/distanthorizons/core/world/EWorldEnvironment;"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDone));
                il.add(new VarInsnNode(Opcodes.LLOAD, 2));
                il.add(new LdcInsnNode(0x80000000L));
                il.add(new InsnNode(Opcodes.LOR));
                il.add(new VarInsnNode(Opcodes.LSTORE, 2));
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "com/seibel/distanthorizons/core/world/EWorldEnvironment", Opcodes.LONG}, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.LLOAD, 2));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "futureId", "J"));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            if (!decDone) {
                for (AbstractInsnNode n : dec.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "io/netty/buffer/ByteBuf", "readInt", "()I")) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx != null && nx.getOpcode() == Opcodes.I2L) {
                            dec.instructions.set(nx, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toUnsignedLong", "(I)J", false));
                            break;
                        }
                    }
                }
            }
            boolean done = initDone && decDone;
            res.record(cTrk, done ? null : writeClass(cn), done);
        }

        // 2k. WorldGenerationQueue.lambda$startClosingAsync$1: skip error log when throwable == null
        {
            ClassNode cn = readClass(m.get(cWgQ));
            MethodNode mn = findMethod(cn, "lambda$startClosingAsync$1", null);
            boolean done = false;
            LabelNode targetClose = null;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/core/util/objects/UncheckedInterruptedException", "isInterrupt", null)) {
                    AbstractInsnNode prev = prevReal(n);
                    AbstractInsnNode nx = nextReal(n);
                    if (nx instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNE) {
                        targetClose = jmp.label;
                        AbstractInsnNode p2 = prev != null ? prevReal(prev) : null;
                        if (p2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNULL) {
                            done = true;
                        } else {
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                            g.add(new JumpInsnNode(Opcodes.IFNULL, targetClose));
                            mn.instructions.insertBefore(prev, g);
                        }
                        break;
                    }
                }
            }
            if (targetClose == null) throw new IllegalStateException("WorldGenerationQueue isInterrupt not found");
            res.record(cWgQ, done ? null : writeClass(cn), done);
        }

        // 2l. GlQuadIndexBuffer.upload: fix inverted resize check (indicesCount > cap || indicesCount * 1.69 < cap)
        {
            ClassNode cn = readClass(m.get(cQib));
            MethodNode mn = findMethod(cn, "upload", "(Ljava/nio/ByteBuffer;I)V");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n.getOpcode() == Opcodes.IF_ICMPLT) {
                    // Check if patched already by looking for DCMPG after multiplying indicesCount
                    done = false;
                    break;
                }
                if (n.getOpcode() == Opcodes.IF_ICMPGT) { done = true; break; }
            }
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lNonNeg = new LabelNode(), lRet = new LabelNode(), lUpload = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFGE, lNonNeg));
                il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new LdcInsnNode("quadCount must be greater than 0"));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
                il.add(new InsnNode(Opcodes.ATHROW));
                il.add(lNonNeg);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
                il.add(new InsnNode(Opcodes.IMUL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "indicesCount", "I"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getCapacity", "()I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "indicesCount", "I"));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lUpload));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "indicesCount", "I"));
                il.add(new InsnNode(Opcodes.I2D));
                il.add(new LdcInsnNode(1.6900000000000002));
                il.add(new InsnNode(Opcodes.DMUL));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new InsnNode(Opcodes.I2D));
                il.add(new InsnNode(Opcodes.DCMPG));
                il.add(new JumpInsnNode(Opcodes.IFGE, lRet));
                il.add(lUpload);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 5125));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "glType", "I"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/seibel/distanthorizons/api/enums/config/EDhApiGpuUploadMethod", "DATA", "Lcom/seibel/distanthorizons/api/enums/config/EDhApiGpuUploadMethod;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "indicesCount", "I"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "glType", "I"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/render/openGl/glObject/enums/GLEnums", "getTypeSize", "(I)I", false));
                il.add(new InsnNode(Opcodes.IMUL));
                il.add(new LdcInsnNode(35044));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/seibel/distanthorizons/common/render/openGl/glObject/buffer/GLIndexBuffer", "uploadBuffer", "(Ljava/nio/ByteBuffer;Lcom/seibel/distanthorizons/api/enums/config/EDhApiGpuUploadMethod;II)V", false));
                il.add(lRet);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            res.record(cQib, done ? null : writeClass(cn), done);
        }

        // 2m. GlDhFogShader.onApplyUniforms: height fog uses height fog getters
        {
            ClassNode cn = readClass(m.get(cGlFog));
            MethodNode mn = findMethod(cn, "onApplyUniforms", null);
            boolean done = containsCall(mn, null, "getHeightFogMinThickness");
            if (!done) {
                String currentUniform = null;
                int changed = 0;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "uHeightFogMin", null)) currentUniform = "MIN";
                    else if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "uHeightFogRange", null)) currentUniform = "RANGE";
                    else if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "uHeightFogDensity", null)) currentUniform = "DENS";
                    else if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "uHeightFogEnabled", null)) currentUniform = null;
                    if (currentUniform != null && n instanceof MethodInsnNode mi) {
                        if ("MIN".equals(currentUniform) && "getFarFogMinThickness".equals(mi.name)) {
                            mi.name = "getHeightFogMinThickness"; changed++;
                        } else if ("RANGE".equals(currentUniform) && "getFarFogMaxThickness".equals(mi.name)) {
                            mi.name = "getHeightFogMaxThickness"; changed++;
                        } else if ("RANGE".equals(currentUniform) && "getFarFogMinThickness".equals(mi.name)) {
                            mi.name = "getHeightFogMinThickness"; changed++;
                        } else if ("DENS".equals(currentUniform) && "getFarFogDensity".equals(mi.name)) {
                            mi.name = "getHeightFogDensity"; changed++;
                        }
                    }
                }
                if (changed != 4) throw new IllegalStateException("GlDhFogShader height fog replacements=" + changed);
            }
            res.record(cGlFog, done ? null : writeClass(cn), done);
        }

        // 2n. FullDataPayloadSender.close(): deactivate sender + clear transferQueue
        {
            ClassNode cn = readClass(m.get(cSender));
            MethodNode mn = findMethod(cn, "close", "()V");
            boolean done = containsCall(mn, "com/seibel/distanthorizons/core/multiplayer/fullData/SharedBandwidthLimit", "setSenderActive");
            if (!done) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == Opcodes.RETURN) ret = n;
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sharedBandwidthLimit", "Lcom/seibel/distanthorizons/core/multiplayer/fullData/SharedBandwidthLimit;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/multiplayer/fullData/SharedBandwidthLimit", "setSenderActive", "(Lcom/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayloadSender;Z)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "transferQueue", "Ljava/util/concurrent/ConcurrentLinkedQueue;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentLinkedQueue", "clear", "()V", false));
                mn.instructions.insertBefore(ret, il);
            }
            res.record(cSender, done ? null : writeClass(cn), done);
        }

        // 2o. NetworkSession.tryHandleMessage: null-check message
        {
            ClassNode cn = readClass(m.get(cSess));
            MethodNode mn = findMethod(cn, "tryHandleMessage", null);
            AbstractInsnNode first = firstReal(mn.instructions);
            boolean done = first instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                && nextReal(first) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL;
            if (!done) {
                LabelNode lOk = new LabelNode();
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(lOk);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insert(il);
            }
            res.record(cSess, done ? null : writeClass(cn), done);
        }

        // 2p. LodRequestModule.startWorldGen: return after failed CAS + closeAsync
        {
            ClassNode cn = readClass(m.get(cLodReq));
            MethodNode mn = findMethod(cn, "startWorldGen", null);
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/generation/queues/AbstractLodRequestState", "closeAsync", "(Z)Ljava/util/concurrent/CompletableFuture;")) {
                    AbstractInsnNode p = nextReal(n);
                    AbstractInsnNode nx = p != null ? nextReal(p) : null;
                    if (nx != null && nx.getOpcode() == Opcodes.RETURN) {
                        done = true;
                    } else if (p != null && p.getOpcode() == Opcodes.POP) {
                        mn.instructions.insert(p, new InsnNode(Opcodes.RETURN));
                    }
                    break;
                }
            }
            res.record(cLodReq, done ? null : writeClass(cn), done);
        }

        // 2q. BeaconRenderHandler: zDiff >= 0 + reset cullingThreadRunning on RejectedExecutionException
        {
            ClassNode cn = readClass(m.get(cBeacon));
            MethodNode rep = findMethod(cn, "replaceRenderingBeacons", null);
            boolean zDone = false;
            for (AbstractInsnNode n : rep.instructions) {
                if (n instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IF_ICMPGE) {
                    AbstractInsnNode p1 = prevReal(n);
                    AbstractInsnNode nx = nextReal(n);
                    if (isFieldInsn(p1, Opcodes.GETFIELD, cn.name + "$BeaconBeamWithWidth", "beaconBlockWidth", "I")
                            && nx instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD
                            && nextReal(nx) instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFLT) {
                        zDone = true;
                        break;
                    }
                }
            }
            if (!zDone) {
                // Pattern: iload xDiff, aload merge, getfield width, if_icmpge L_SKIP, iload zDiff, aload merge, getfield width, if_icmpge L_SKIP
                for (AbstractInsnNode n : rep.instructions) {
                    if (n instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IF_ICMPGE) {
                        AbstractInsnNode p1 = prevReal(n);
                        AbstractInsnNode a1 = nextReal(n); // iload zDiff
                        AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                        AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                        AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null;
                        if (isFieldInsn(p1, Opcodes.GETFIELD, cn.name + "$BeaconBeamWithWidth", "beaconBlockWidth", "I")
                                && a1 instanceof VarInsnNode vz && vz.getOpcode() == Opcodes.ILOAD
                                && isFieldInsn(a3, Opcodes.GETFIELD, cn.name + "$BeaconBeamWithWidth", "beaconBlockWidth", "I")
                                && a4 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IF_ICMPGE) {
                            InsnList chk = new InsnList();
                            chk.add(new VarInsnNode(Opcodes.ILOAD, vz.var));
                            chk.add(new JumpInsnNode(Opcodes.IFLT, j2.label));
                            rep.instructions.insert(n, chk);
                            break;
                        }
                    }
                }
            }
            MethodNode upd = findMethod(cn, "tryUpdateBeaconCullingAsync", null);
            boolean rDone = false;
            for (TryCatchBlockNode tcb : upd.tryCatchBlocks) {
                if ("java/util/concurrent/RejectedExecutionException".equals(tcb.type)) {
                    AbstractInsnNode st = nextReal(tcb.handler);
                    // after astore
                    AbstractInsnNode nxt = st != null ? nextReal(st) : null;
                    if (nxt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                        rDone = true;
                    } else if (st instanceof VarInsnNode) {
                        InsnList rst = new InsnList();
                        rst.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rst.add(new InsnNode(Opcodes.ICONST_0));
                        rst.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cullingThreadRunning", "Z"));
                        upd.instructions.insert(st, rst);
                    }
                    break;
                }
            }
            boolean done = zDone && rDone;
            res.record(cBeacon, done ? null : writeClass(cn), done);
        }

        // 2r. BiomeWrapper.isColdBiome: null-check this.biome
        {
            ClassNode cn = readClass(m.get(cBiome));
            MethodNode mn = findMethod(cn, "isColdBiome", "()Z");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n.getOpcode() == Opcodes.IFNONNULL) { done = true; break; }
            }
            if (!done) {
                LabelNode lOk = new LabelNode();
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "biome", "Lnet/minecraft/core/Holder;"));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lOk);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insert(il);
            }
            res.record(cBiome, done ? null : writeClass(cn), done);
        }

        // 2s. DhRoughSurfaceGenerator.findSuperFlatHeight: avoid / by zero when heightCountRef == 0
        {
            ClassNode cn = readClass(m.get(cRough));
            MethodNode mn = findMethod(cn, "findSuperFlatHeight", null);
            boolean done = hasMethod(cn, "oalgo$safeDiv", "(II)I");
            if (!done) {
                MethodNode sd = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeDiv", "(II)I", null, null);
                LabelNode lOk = new LabelNode();
                sd.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                sd.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                sd.instructions.add(new InsnNode(Opcodes.ICONST_0));
                sd.instructions.add(new InsnNode(Opcodes.IRETURN));
                sd.instructions.add(lOk);
                sd.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                sd.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                sd.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                sd.instructions.add(new InsnNode(Opcodes.IDIV));
                sd.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(sd);

                boolean rep = false;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n.getOpcode() == Opcodes.IDIV) {
                        mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeDiv", "(II)I", false));
                        rep = true;
                        break;
                    }
                }
                if (!rep) throw new IllegalStateException("findSuperFlatHeight IDIV not found");
            }
            res.record(cRough, done ? null : writeClass(cn), done);
        }

        // 2t. ChunkCompoundTagParser: logErrorAndReturnException returns RuntimeException + safe readLight (Y tag, len==2048, independent Block/SkyLight)
        {
            ClassNode cn = readClass(m.get(cNbt));
            MethodNode logEx = findMethod(cn, "logErrorAndReturnException", "(Ljava/lang/String;)Ljava/lang/RuntimeException;");
            boolean exDone = false;
            for (AbstractInsnNode n : logEx.instructions) {
                if (n instanceof TypeInsnNode ti && "java/lang/RuntimeException".equals(ti.desc)) { exDone = true; break; }
            }
            if (!exDone) {
                for (AbstractInsnNode n : logEx.instructions) {
                    if (n.getOpcode() == Opcodes.ARETURN) {
                        AbstractInsnNode prev = prevReal(n);
                        if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                            InsnList mk = new InsnList();
                            mk.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
                            mk.add(new InsnNode(Opcodes.DUP));
                            mk.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            mk.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/String;)V", false));
                            logEx.instructions.insertBefore(prev, mk);
                            logEx.instructions.remove(prev);
                            break;
                        }
                    }
                }
            }
            boolean lightHelperDone = hasMethod(cn, "oalgo$applySectionLight",
                "(Lnet/minecraft/nbt/CompoundTag;Lcom/seibel/distanthorizons/core/wrapperInterfaces/chunk/ChunkLightStorage;Lcom/seibel/distanthorizons/core/wrapperInterfaces/chunk/ChunkLightStorage;IZ)Z");
            if (!lightHelperDone) {
                // Remove any legacy broken helper using core/dataObjects/ChunkLightStorage
                cn.methods.removeIf(mm -> mm.name.equals("oalgo$applySectionLight")
                    && mm.desc.contains("core/dataObjects/ChunkLightStorage"));
                String lightCls = "com/seibel/distanthorizons/core/wrapperInterfaces/chunk/ChunkLightStorage";
                String lightDesc = "L" + lightCls + ";";
                MethodNode ap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$applySectionLight",
                    "(Lnet/minecraft/nbt/CompoundTag;" + lightDesc + lightDesc + "IZ)Z",
                    null, null);
                // Locals: 0=tag, 1=blockStorage, 2=skyStorage, 3=minY, 4=foundSkyLight
                // 5=blockArr, 6=skyArr, 7=secY, 8=hasBlock, 9=hasSky, 10=rx, 11=rz, 12=ry, 13=idx, 14=y
                InsnList il = ap.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("BlockLight"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/wrappers/worldGeneration/chunkFileHandling/CompoundTagUtil", "getByteArray", "(Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)[B", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("SkyLight"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/wrappers/worldGeneration/chunkFileHandling/CompoundTagUtil", "getByteArray", "(Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)[B", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new LdcInsnNode("Y"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/wrappers/worldGeneration/chunkFileHandling/CompoundTagUtil", "getByte", "(Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)B", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 7));
                // hasBlock = (blockArr != null && blockArr.length == 2048)
                LabelNode lHB0 = new LabelNode(), lHB1 = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lHB0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lHB0));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lHB1));
                il.add(lHB0);
                il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                    "net/minecraft/nbt/CompoundTag",
                    lightCls,
                    lightCls,
                    Opcodes.INTEGER, Opcodes.INTEGER, "[B", "[B", Opcodes.INTEGER}, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(lHB1);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
                il.add(new VarInsnNode(Opcodes.ISTORE, 8));
                // hasSky = (skyArr != null && skyArr.length == 2048)
                LabelNode lHS0 = new LabelNode(), lHS1 = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lHS0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lHS0));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lHS1));
                il.add(lHS0);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(lHS1);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
                il.add(new VarInsnNode(Opcodes.ISTORE, 9));
                // if (hasSky) foundSkyLight = true;
                LabelNode lCheckWork = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ILOAD, 9));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckWork));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ISTORE, 4));
                il.add(lCheckWork);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                // if (!hasBlock && !hasSky && !foundSkyLight) return foundSkyLight;
                LabelNode lDoLoops = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ILOAD, 8));
                il.add(new JumpInsnNode(Opcodes.IFNE, lDoLoops));
                il.add(new VarInsnNode(Opcodes.ILOAD, 9));
                il.add(new JumpInsnNode(Opcodes.IFNE, lDoLoops));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new JumpInsnNode(Opcodes.IFNE, lDoLoops));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lDoLoops);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                // Also respect minY <= secY*16 < max (caller checks storage bounds via set, safe)
                LabelNode lX = new LabelNode(), lXEnd = new LabelNode(), lZ = new LabelNode(), lZEnd = new LabelNode(), lY = new LabelNode(), lYEnd = new LabelNode();
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 10));
                il.add(lX);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 10));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lXEnd));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 11));
                il.add(lZ);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lZEnd));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 12));
                il.add(lY);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lYEnd));
                // idx = ry * 256 + rz * 16 + rx; y = ry + (secY << 4);
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new InsnNode(Opcodes.ICONST_4));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ILOAD, 10));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ISTORE, 13));
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                il.add(new InsnNode(Opcodes.ICONST_4));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ISTORE, 14));
                // if (hasBlock) blockStorage.set(rx, y, rz, getNibbleAtIndex(blockArr, idx))
                LabelNode lSkipB = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ILOAD, 8));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lSkipB));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 10));
                il.add(new VarInsnNode(Opcodes.ILOAD, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 13));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getNibbleAtIndex", "([BI)B", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lightCls, "set", "(IIII)V", false));
                il.add(lSkipB);
                il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
                // if (hasSky) skyStorage.set(rx, y, rz, getNibbleAtIndex(skyArr, idx)) else if (foundSkyLight && (skyArr == null || skyArr.length == 0)) skyStorage.set(rx, y, rz, 15)
                LabelNode lElseS = new LabelNode(), lEndS = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ILOAD, 9));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lElseS));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 10));
                il.add(new VarInsnNode(Opcodes.ILOAD, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new VarInsnNode(Opcodes.ILOAD, 13));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getNibbleAtIndex", "([BI)B", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lightCls, "set", "(IIII)V", false));
                il.add(new JumpInsnNode(Opcodes.GOTO, lEndS));
                il.add(lElseS);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lEndS));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                LabelNode lSet15 = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFNULL, lSet15));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                il.add(new JumpInsnNode(Opcodes.IFNE, lEndS));
                il.add(lSet15);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 10));
                il.add(new VarInsnNode(Opcodes.ILOAD, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lightCls, "set", "(IIII)V", false));
                il.add(lEndS);
                il.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
                il.add(new IincInsnNode(12, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lY));
                il.add(lYEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new IincInsnNode(11, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lZ));
                il.add(lZEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new IincInsnNode(10, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lX));
                il.add(lXEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(ap);

                // Patch readLight body cleanly
                MethodNode rl = findMethod(cn, "readLight", null);
                rl.instructions.clear();
                rl.tryCatchBlocks.clear();
                rl.localVariables = null;
                LabelNode lNotList = new LabelNode(), lSecLoop = new LabelNode(), lSecEnd = new LabelNode(), lIsComp = new LabelNode();
                LabelNode lNoNullLog = new LabelNode(), lNotListLog = new LabelNode(), lBadCompLog = new LabelNode();
                InsnList r = rl.instructions;
                r.add(new TypeInsnNode(Opcodes.NEW, cn.name + "$CombinedChunkLightStorage"));
                r.add(new InsnNode(Opcodes.DUP));
                r.add(new VarInsnNode(Opcodes.ALOAD, 0));
                r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper", "getInclusiveMinBuildHeight", "(Lnet/minecraft/world/level/chunk/ChunkAccess;)I", false));
                r.add(new VarInsnNode(Opcodes.ALOAD, 0));
                r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper", "getExclusiveMaxBuildHeight", "(Lnet/minecraft/world/level/chunk/ChunkAccess;)I", false));
                r.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name + "$CombinedChunkLightStorage", "<init>", "(II)V", false));
                r.add(new VarInsnNode(Opcodes.ASTORE, 2));
                r.add(new VarInsnNode(Opcodes.ALOAD, 2));
                r.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$CombinedChunkLightStorage", "blockLightStorage", lightDesc));
                r.add(new VarInsnNode(Opcodes.ASTORE, 3));
                r.add(new VarInsnNode(Opcodes.ALOAD, 2));
                r.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$CombinedChunkLightStorage", "skyLightStorage", lightDesc));
                r.add(new VarInsnNode(Opcodes.ASTORE, 4));
                r.add(new InsnNode(Opcodes.ICONST_0));
                r.add(new VarInsnNode(Opcodes.ISTORE, 5));
                r.add(new VarInsnNode(Opcodes.ALOAD, 1));
                r.add(new LdcInsnNode("sections"));
                r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "get", "(Ljava/lang/String;)Lnet/minecraft/nbt/Tag;", false));
                r.add(new VarInsnNode(Opcodes.ASTORE, 6));
                r.add(new VarInsnNode(Opcodes.ALOAD, 6));
                r.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotList));
                r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lightingSectionErrorLogged", "Z"));
                r.add(new JumpInsnNode(Opcodes.IFNE, lNoNullLog));
                r.add(new InsnNode(Opcodes.ICONST_1));
                r.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "lightingSectionErrorLogged", "Z"));
                r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lcom/seibel/distanthorizons/core/logging/DhLogger;"));
                r.add(new LdcInsnNode("No sections found for chunk data; chunk data may be out of date."));
                r.add(new InsnNode(Opcodes.ICONST_0));
                r.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/logging/DhLogger", "error", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
                r.add(lNoNullLog);
                r.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                    "net/minecraft/world/level/chunk/ChunkAccess", "net/minecraft/nbt/CompoundTag",
                    cn.name + "$CombinedChunkLightStorage",
                    lightCls,
                    lightCls,
                    Opcodes.INTEGER, "net/minecraft/nbt/Tag"}, 0, new Object[0]));
                r.add(new InsnNode(Opcodes.ACONST_NULL));
                r.add(new InsnNode(Opcodes.ARETURN));
                r.add(lNotList);
                r.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                r.add(new VarInsnNode(Opcodes.ALOAD, 6));
                r.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/nbt/ListTag"));
                LabelNode lListOk = new LabelNode();
                r.add(new JumpInsnNode(Opcodes.IFNE, lListOk));
                r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lightingSectionErrorLogged", "Z"));
                r.add(new JumpInsnNode(Opcodes.IFNE, lNotListLog));
                r.add(new InsnNode(Opcodes.ICONST_1));
                r.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "lightingSectionErrorLogged", "Z"));
                r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lcom/seibel/distanthorizons/core/logging/DhLogger;"));
                r.add(new LdcInsnNode("Chunk section tag list has unexpected type."));
                r.add(new InsnNode(Opcodes.ICONST_0));
                r.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/logging/DhLogger", "error", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
                r.add(lNotListLog);
                r.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                r.add(new InsnNode(Opcodes.ACONST_NULL));
                r.add(new InsnNode(Opcodes.ARETURN));
                r.add(lListOk);
                r.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                r.add(new VarInsnNode(Opcodes.ALOAD, 6));
                r.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/ListTag"));
                r.add(new VarInsnNode(Opcodes.ASTORE, 7));
                r.add(new VarInsnNode(Opcodes.ALOAD, 0));
                r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/seibel/distanthorizons/common/wrappers/chunk/ChunkWrapper", "getInclusiveMinBuildHeight", "(Lnet/minecraft/world/level/chunk/ChunkAccess;)I", false));
                r.add(new VarInsnNode(Opcodes.ISTORE, 8));
                r.add(new InsnNode(Opcodes.ICONST_0));
                r.add(new VarInsnNode(Opcodes.ISTORE, 9));
                r.add(lSecLoop);
                r.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"net/minecraft/nbt/ListTag", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
                r.add(new VarInsnNode(Opcodes.ILOAD, 9));
                r.add(new VarInsnNode(Opcodes.ALOAD, 7));
                r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "size", "()I", false));
                r.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSecEnd));
                r.add(new VarInsnNode(Opcodes.ALOAD, 7));
                r.add(new VarInsnNode(Opcodes.ILOAD, 9));
                r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "get", "(I)Lnet/minecraft/nbt/Tag;", false));
                r.add(new VarInsnNode(Opcodes.ASTORE, 10));
                r.add(new VarInsnNode(Opcodes.ALOAD, 10));
                r.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/nbt/CompoundTag"));
                r.add(new JumpInsnNode(Opcodes.IFNE, lIsComp));
                r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "lightingSectionErrorLogged", "Z"));
                r.add(new JumpInsnNode(Opcodes.IFNE, lBadCompLog));
                r.add(new InsnNode(Opcodes.ICONST_1));
                r.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "lightingSectionErrorLogged", "Z"));
                r.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lcom/seibel/distanthorizons/core/logging/DhLogger;"));
                r.add(new LdcInsnNode("Chunk section tag has unexpected type."));
                r.add(new InsnNode(Opcodes.ICONST_0));
                r.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                r.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/logging/DhLogger", "error", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
                r.add(lBadCompLog);
                r.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/nbt/Tag"}, 0, null));
                r.add(new InsnNode(Opcodes.ACONST_NULL));
                r.add(new InsnNode(Opcodes.ARETURN));
                r.add(lIsComp);
                r.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                r.add(new VarInsnNode(Opcodes.ALOAD, 10));
                r.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
                r.add(new VarInsnNode(Opcodes.ALOAD, 3));
                r.add(new VarInsnNode(Opcodes.ALOAD, 4));
                r.add(new VarInsnNode(Opcodes.ILOAD, 8));
                r.add(new VarInsnNode(Opcodes.ILOAD, 5));
                r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$applySectionLight",
                    "(Lnet/minecraft/nbt/CompoundTag;" + lightDesc + lightDesc + "IZ)Z", false));
                r.add(new VarInsnNode(Opcodes.ISTORE, 5));
                r.add(new IincInsnNode(9, 1));
                r.add(new JumpInsnNode(Opcodes.GOTO, lSecLoop));
                r.add(lSecEnd);
                r.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                r.add(new VarInsnNode(Opcodes.ALOAD, 2));
                r.add(new InsnNode(Opcodes.ARETURN));
            }
            boolean done = exDone && lightHelperDone;
            res.record(cNbt, done ? null : writeClass(cn), done);
        }

        // 2u. ClassicConfigGUI$DhButtonEntry + DhConfigScreen: drop dead TEXT_BY_WIDGET leak + null guard + clear onClose
        {
            ClassNode cn = readClass(m.get(cGuiBtn));
            MethodNode ctor = findMethod(cn, "<init>", null);
            boolean done = true;
            for (AbstractInsnNode n : ctor.instructions) {
                if (isFieldInsn(n, Opcodes.GETSTATIC, cn.name, "TEXT_BY_WIDGET", null)) {
                    AbstractInsnNode a1 = nextReal(n); // aload button
                    AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null; // aload text
                    AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null; // invokeinterface Map.put
                    AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null; // pop
                    if (a4 != null && a4.getOpcode() == Opcodes.POP) {
                        ctor.instructions.remove(n);
                        ctor.instructions.remove(a1);
                        ctor.instructions.remove(a2);
                        ctor.instructions.remove(a3);
                        ctor.instructions.remove(a4);
                        done = false;
                    }
                    break;
                }
            }
            Object[] ctorFullLocals = new Object[]{
                cn.name,
                "com/seibel/distanthorizons/common/wrappers/gui/classicConfig/DhConfigScreen",
                "com/seibel/distanthorizons/core/config/types/AbstractConfigBase",
                "net/minecraft/client/gui/components/AbstractWidget",
                "net/minecraft/network/chat/Component",
                "net/minecraft/client/gui/components/AbstractWidget",
                "net/minecraft/client/gui/components/AbstractWidget"
            };
            for (AbstractInsnNode n : ctor.instructions) {
                if (isFieldInsn(n, Opcodes.GETSTATIC, cn.name, "BUTTON_BY_WIDGET", null)) {
                    AbstractInsnNode prev = prevReal(n);
                    if (!(prev instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL)) {
                        AbstractInsnNode a1 = nextReal(n); // aload button (3)
                        AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null; // aload this
                        AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null; // put
                        AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null; // pop
                        if (a1 instanceof VarInsnNode vb && a4 != null && a4.getOpcode() == Opcodes.POP) {
                            LabelNode lSkip = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ALOAD, vb.var));
                            g.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                            ctor.instructions.insertBefore(n, g);
                            InsnList end = new InsnList();
                            end.add(lSkip);
                            // JVMS 4.10.1.9: first StackMapFrame in <init> after super() MUST be F_FULL with
                            // initialized `this` (F_SAME inherits uninitializedThis and causes VerifyError!).
                            end.add(new FrameNode(Opcodes.F_FULL, ctorFullLocals.length, ctorFullLocals, 0, new Object[0]));
                            ctor.instructions.insert(a4, end);
                            done = false;
                        }
                    } else {
                        // Already-v25-patched JAR: upgrade broken F_SAME at IFNULL target to F_FULL!
                        LabelNode lSkip = ((JumpInsnNode) prev).label;
                        AbstractInsnNode cur = lSkip.getNext();
                        FrameNode foundFrame = null;
                        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
                            if (cur instanceof FrameNode fn) { foundFrame = fn; break; }
                            cur = cur.getNext();
                        }
                        if (foundFrame == null) {
                            ctor.instructions.insert(lSkip, new FrameNode(Opcodes.F_FULL, ctorFullLocals.length, ctorFullLocals, 0, new Object[0]));
                            done = false;
                        } else if (foundFrame.type != Opcodes.F_FULL) {
                            ctor.instructions.set(foundFrame, new FrameNode(Opcodes.F_FULL, ctorFullLocals.length, ctorFullLocals, 0, new Object[0]));
                            done = false;
                        }
                    }
                    break;
                }
            }
            res.record(cGuiBtn, done ? null : writeClass(cn), done);
        }
        {
            ClassNode cn = readClass(m.get(cCfgScr));
            MethodNode oc = findMethod(cn, "onClose", "()V");
            boolean done = containsCall(oc, "java/util/Map", "clear");
            if (!done) {
                InsnList il = new InsnList();
                il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "com/seibel/distanthorizons/common/wrappers/gui/classicConfig/ClassicConfigGUI$DhButtonEntry",
                    "BUTTON_BY_WIDGET", "Ljava/util/Map;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
                oc.instructions.insert(il);
            }
            res.record(cCfgScr, done ? null : writeClass(cn), done);
        }

        // 2v. AbstractDhServerLevel: weak-keyed synchronized set for oalgo$registeredPlayers (prevents player leak)
        {
            ClassNode cn = readClass(m.get(cSrvLvl));
            MethodNode ctor = findMethod(cn, "<init>",
                "(Lcom/seibel/distanthorizons/core/file/structure/ISaveStructure;Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/IServerLevelWrapper;Lcom/seibel/distanthorizons/core/multiplayer/server/ServerPlayerStateManager;Z)V");
            boolean done = containsCall(ctor, "java/util/Collections", "synchronizedSet");
            if (!done) {
                boolean replaced = false;
                for (AbstractInsnNode n : ctor.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap", "newKeySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;")) {
                        InsnList rep = new InsnList();
                        rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
                        rep.add(new InsnNode(Opcodes.DUP));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedSet", "(Ljava/util/Set;)Ljava/util/Set;", false));
                        ctor.instructions.insertBefore(n, rep);
                        ctor.instructions.remove(n);
                        replaced = true;
                        break;
                    }
                }
                if (!replaced) throw new IllegalStateException("ConcurrentHashMap.newKeySet not found in AbstractDhServerLevel.<init>");
            }
            res.record(cSrvLvl, done ? null : writeClass(cn), done);
        }

        return res;
    }

    // =========================================================================
    // 3. iris-neoforge-1.12.5+mc26.4.1.jar
    // =========================================================================
    private static PatchResult runIris(ZipFile zf) throws IOException {
        PatchResult res = new PatchResult();
        String cSk = "net/irisshaders/iris/pipeline/programs/ShaderKey.class";
        String cHand = "net/irisshaders/iris/pathways/HandRenderer.class";
        String cSm = "net/irisshaders/iris/shadows/ShadowMatrices.class";
        String cSr = "net/irisshaders/iris/shadows/ShadowRenderer.class";
        String cSz = "net/irisshaders/iris/shadows/frustum/advanced/SafeZoneCullingFrustum.class";
        String cAsc = "net/irisshaders/iris/compat/dh/mixin/MixinAdvancedShadowCullingFrustum.class";
        String cLink = "net/irisshaders/iris/gui/element/widget/LinkElementWidget.class";
        String cWin = "net/irisshaders/iris/mixin/MixinWindow.class";
        String cPbrT = "net/irisshaders/iris/pbr/texture/PBRType.class";
        String cPbrA = "net/irisshaders/iris/pbr/texture/PBRAtlasTexture.class";
        String cMip = "net/irisshaders/iris/pbr/mipmap/AbstractMipmapGenerator.class";
        String cPd = "net/irisshaders/iris/shaderpack/properties/PackDirectives.class";
        String cLeg = "net/irisshaders/iris/shaderpack/materialmap/LegacyIdMap.class";
        String cGsm = "net/irisshaders/iris/mixin/MixinGlStateManager_FramebufferBinding.class";
        String cVkc = "net/irisshaders/iris/vulkan/VulkanComputePipeline.class";
        String cGlrb = "net/irisshaders/iris/opengl/GlRenderBackend.class";
        String cComp = "net/irisshaders/iris/pipeline/CompositeRenderer.class";
        String cShComp = "net/irisshaders/iris/shadows/ShadowCompositeRenderer.class";
        String cCtCore = "net/irisshaders/iris/pipeline/transform/transformer/CompositeCoreTransformer.class";
        String cCt = "net/irisshaders/iris/pipeline/transform/transformer/CompositeTransformer.class";
        String cUpd = "net/irisshaders/iris/UpdateChecker.class";
        String cSps = "net/irisshaders/iris/gui/screen/ShaderPackScreen.class";
        String cProf = "net/irisshaders/iris/shaderpack/option/ProfileSet.class";
        String cDhc = "net/irisshaders/iris/compat/dh/DHCompatInternal.class";
        String cIet = "net/irisshaders/iris/vertices/sodium/IrisEntityToTerrainVertexSerializer.class";
        Map<String, byte[]> m = readEntries(zf, List.of(
            cSk, cHand, cSm, cSr, cSz, cAsc, cLink, cWin, cPbrT, cPbrA, cMip, cPd, cLeg,
            cGsm, cVkc, cGlrb, cComp, cShComp, cCtCore, cCt, cUpd, cSps, cProf, cDhc, cIet
        ));

        // 3a. ShaderKey.findBestMatch: demote "Found fine program match for " warn -> debug
        {
            ClassNode cn = readClass(m.get(cSk));
            MethodNode mn = findMethod(cn, "findBestMatch", null);
            boolean done = false;
            boolean sawFine = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("Found fine program match")) sawFine = true;
                else if (n instanceof InvokeDynamicInsnNode ind && ind.bsmArgs != null) {
                    for (Object a : ind.bsmArgs) if (a instanceof String s && s.contains("Found fine program match")) sawFine = true;
                }
                if (sawFine && isMethodCall(n, Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/IrisLogging", "warn", "(Ljava/lang/String;)V")) {
                    ((MethodInsnNode) n).name = "debug";
                    done = false;
                    sawFine = false;
                    break;
                }
                if (sawFine && isMethodCall(n, Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/IrisLogging", "debug", "(Ljava/lang/String;)V")) {
                    done = true;
                    break;
                }
            }
            res.record(cSk, done ? null : writeClass(cn), done);
        }

        // 3b. HandRenderer.setupGlState: m32 0.4375F -> 0.875F (Reverse-Z)
        {
            ClassNode cn = readClass(m.get(cHand));
            MethodNode mn = findMethod(cn, "setupGlState", null);
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode ldc && Float.valueOf(0.875F).equals(ldc.cst)) { done = true; break; }
                if (n instanceof LdcInsnNode ldc && Float.valueOf(0.4375F).equals(ldc.cst)) {
                    ldc.cst = 0.875F;
                    done = false;
                    break;
                }
            }
            res.record(cHand, done ? null : writeClass(cn), done);
        }

        // 3c. ShadowMatrices.createPerspectiveMatrix: m33 1.0F -> 0.0F
        {
            ClassNode cn = readClass(m.get(cSm));
            MethodNode mn = findMethod(cn, "createPerspectiveMatrix", "(F)Lorg/joml/Matrix4f;");
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESPECIAL, "org/joml/Matrix4f", "<init>", "(FFFFFFFFFFFFFFFF)V")) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev != null && prev.getOpcode() == Opcodes.FCONST_1) {
                        mn.instructions.set(prev, new InsnNode(Opcodes.FCONST_0));
                        done = false;
                    }
                    break;
                }
            }
            res.record(cSm, done ? null : writeClass(cn), done);
        }

        // 3d. ShadowRenderer.createShadowFrustum: return holder when distance == 0.0 && !hasSafeZone
        {
            ClassNode cn = readClass(m.get(cSr));
            MethodNode mn = findMethod(cn, "createShadowFrustum", null);
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESPECIAL, "net/irisshaders/iris/shadows/frustum/CullEverythingFrustum", "<init>", "()V")) {
                    AbstractInsnNode cur = n;
                    while (cur != null && !isMethodCall(cur, Opcodes.INVOKEVIRTUAL, null, "setInfo", null)) cur = cur.getNext();
                    if (cur != null) {
                        AbstractInsnNode nx = nextReal(cur);
                        if (nx != null && nx.getOpcode() == Opcodes.ARETURN) {
                            done = true;
                        } else if (nx != null && nx.getOpcode() == Opcodes.POP) {
                            mn.instructions.set(nx, new InsnNode(Opcodes.ARETURN));
                        } else {
                            throw new IllegalStateException("ShadowRenderer setInfo POP not found");
                        }
                        break;
                    }
                }
            }
            res.record(cSr, done ? null : writeClass(cn), done);
        }

        // 3e. SafeZoneCullingFrustum.isVisible(AABB) + MixinAdvancedShadowCullingFrustum.intersects: != 0 -> != -3
        for (String cF : new String[]{cSz, cAsc}) {
            ClassNode cn = readClass(m.get(cF));
            MethodNode mn = findMethod(cn, cF.equals(cSz) ? "isVisible" : "intersects",
                cF.equals(cSz) ? "(Lnet/minecraft/world/phys/AABB;)Z" : "(IIII)Z");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, cn.name, "isVisible", "(DDDDDD)I")) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == Opcodes.ICONST_M1 - 2) { done = true; break; }
                    if (nx instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == -3) { done = true; break; }
                    if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                        mn.instructions.insertBefore(nx, new IntInsnNode(Opcodes.BIPUSH, -3));
                        j.setOpcode(Opcodes.IF_ICMPEQ);
                        done = false;
                        break;
                    }
                }
            }
            res.record(cF, done ? null : writeClass(cn), done);
        }

        // 3f. LinkElementWidget.render: arrow color 268435455 -> -1
        {
            ClassNode cn = readClass(m.get(cLink));
            MethodNode mn = findMethod(cn, "render", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode ldc && Integer.valueOf(268435455).equals(ldc.cst)) {
                    mn.instructions.set(n, new InsnNode(Opcodes.ICONST_M1));
                    done = false;
                    break;
                }
            }
            res.record(cLink, done ? null : writeClass(cn), done);
        }

        // 3g. MixinWindow.iris$enableDebugContext: SDL_GL_SetAttribute(1,1) -> (19,3)
        {
            ClassNode cn = readClass(m.get(cWin));
            MethodNode mn = findMethod(cn, "iris$enableDebugContext", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESTATIC, "org/lwjgl/sdl/SDLVideo", "SDL_GL_SetAttribute", "(II)Z")) {
                    AbstractInsnNode b = prevReal(n);
                    AbstractInsnNode a = b != null ? prevReal(b) : null;
                    if (a != null && a.getOpcode() == Opcodes.ICONST_1 && b.getOpcode() == Opcodes.ICONST_1) {
                        mn.instructions.set(a, new IntInsnNode(Opcodes.BIPUSH, 19));
                        mn.instructions.set(b, new InsnNode(Opcodes.ICONST_3));
                        done = false;
                    }
                    break;
                }
            }
            res.record(cWin, done ? null : writeClass(cn), done);
        }

        // 3h. PBRType.removeSuffix: guard extensionIndex == -1
        {
            ClassNode cn = readClass(m.get(cPbrT));
            MethodNode mn = findMethod(cn, "removeSuffix", "(Ljava/lang/String;)Ljava/lang/String;");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n.getOpcode() == Opcodes.ICONST_M1) { done = true; break; }
            }
            if (!done) {
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "org/apache/commons/io/FilenameUtils", "indexOfExtension", null)) {
                        AbstractInsnNode st = nextReal(n);
                        if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE) {
                            LabelNode lOk = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ILOAD, sv.var));
                            g.add(new InsnNode(Opcodes.ICONST_M1));
                            g.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lOk));
                            g.add(new InsnNode(Opcodes.ACONST_NULL));
                            g.add(new InsnNode(Opcodes.ARETURN));
                            g.add(lOk);
                            g.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                            mn.instructions.insert(st, g);
                            // Fix subsequent F_APPEND frame (L4) which originally expected [] as previous frame
                            for (AbstractInsnNode f = mn.instructions.getFirst(); f != null; f = f.getNext()) {
                                if (f instanceof FrameNode fn && fn.type == Opcodes.F_APPEND && fn.local != null && fn.local.size() == 3) {
                                    mn.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                                        "java/lang/String", Opcodes.INTEGER, "java/lang/String", "net/irisshaders/iris/pbr/texture/PBRType"
                                    }, 0, new Object[0]));
                                    break;
                                }
                            }
                            break;
                        }
                    }
                }
            }
            res.record(cPbrT, done ? null : writeClass(cn), done);
        }

        // 3i. PBRAtlasTexture.uploadInitialContents: createTextureView(tex, level, 1)
        {
            ClassNode cn = readClass(m.get(cPbrA));
            MethodNode mn = findMethod(cn, "uploadInitialContents", "()V");
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEINTERFACE, "com/mojang/renderpearl/api/device/GpuDevice", "createTextureView",
                        "(Lcom/mojang/renderpearl/api/textures/GpuTexture;)Lcom/mojang/renderpearl/api/textures/GpuTextureView;")) {
                    int levelVar = -1;
                    int steps = 0;
                    for (AbstractInsnNode p = n.getPrevious(); p != null && steps < 12; p = p.getPrevious(), steps++) {
                        if (isMethodCall(p, Opcodes.INVOKEVIRTUAL, null, "uploadFirstFrame", null)) {
                            AbstractInsnNode lv = prevReal(p);
                            if (lv instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD) levelVar = v.var;
                            break;
                        }
                    }
                    if (levelVar == -1) continue;
                    InsnList args = new InsnList();
                    args.add(new VarInsnNode(Opcodes.ILOAD, levelVar));
                    args.add(new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.insertBefore(n, args);
                    ((MethodInsnNode) n).desc = "(Lcom/mojang/renderpearl/api/textures/GpuTexture;II)Lcom/mojang/renderpearl/api/textures/GpuTextureView;";
                    done = false;
                    break;
                }
            }
            res.record(cPbrA, done ? null : writeClass(cn), done);
        }

        // 3j. AbstractMipmapGenerator.generateMipLevels: clamp dims >= 1 and sample coords < prevW/prevH
        {
            ClassNode cn = readClass(m.get(cMip));
            MethodNode mn = findMethod(cn, "generateMipLevels", "([Lcom/mojang/blaze3d/platform/NativeImage;I)[Lcom/mojang/blaze3d/platform/NativeImage;");
            boolean done = containsCall(mn, "java/lang/Math", "max");
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lRetOrig = new LabelNode(), lLoop = new LabelNode(), lDone = new LabelNode();
                LabelNode lX = new LabelNode(), lXEnd = new LabelNode(), lY = new LabelNode(), lYEnd = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lRetOrig));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lRetOrig);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "com/mojang/blaze3d/platform/NativeImage"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFLE, lDone));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ISTORE, 4));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"[Lcom/mojang/blaze3d/platform/NativeImage;", Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));
                // prev = level == 1 ? image[0] : newImages[level - 1]
                LabelNode lPrevNew = new LabelNode(), lHavePrev = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lPrevNew));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.AALOAD));
                il.add(new JumpInsnNode(Opcodes.GOTO, lHavePrev));
                il.add(lPrevNew);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new InsnNode(Opcodes.AALOAD));
                il.add(lHavePrev);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"com/mojang/blaze3d/platform/NativeImage"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 7));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISHR));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 8));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISHR));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 9));
                il.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/blaze3d/platform/NativeImage"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ILOAD, 8));
                il.add(new VarInsnNode(Opcodes.ILOAD, 9));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/blaze3d/platform/NativeImage", "<init>", "(IIZ)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 10));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 11));
                il.add(lX);
                il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
                    cn.name, "[Lcom/mojang/blaze3d/platform/NativeImage;", Opcodes.INTEGER,
                    "[Lcom/mojang/blaze3d/platform/NativeImage;", Opcodes.INTEGER,
                    "com/mojang/blaze3d/platform/NativeImage",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                    "com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER}, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new VarInsnNode(Opcodes.ILOAD, 8));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lXEnd));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 12));
                il.add(lY);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new VarInsnNode(Opcodes.ILOAD, 9));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lYEnd));
                // x0=min(x*2, prevW-1), x1=min(x*2+1, prevW-1), y0=min(y*2, prevH-1), y1=min(y*2+1, prevH-1)
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 13));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 15));
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 16));
                il.add(new VarInsnNode(Opcodes.ALOAD, 10));
                il.add(new VarInsnNode(Opcodes.ILOAD, 11));
                il.add(new VarInsnNode(Opcodes.ILOAD, 12));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 13));
                il.add(new VarInsnNode(Opcodes.ILOAD, 15));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 15));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 13));
                il.add(new VarInsnNode(Opcodes.ILOAD, 16));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 16));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "blend", "(IIII)I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "setPixel", "(III)V", false));
                il.add(new IincInsnNode(12, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lY));
                il.add(lYEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new IincInsnNode(11, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lX));
                il.add(lXEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 10));
                il.add(new InsnNode(Opcodes.AASTORE));
                il.add(new IincInsnNode(4, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                    cn.name, "[Lcom/mojang/blaze3d/platform/NativeImage;", Opcodes.INTEGER,
                    "[Lcom/mojang/blaze3d/platform/NativeImage;"}, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.AALOAD));
                il.add(new InsnNode(Opcodes.AASTORE));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
            res.record(cMip, done ? null : writeClass(cn), done);
        }

        // 3k. PackDirectives: drynessHalflife writes drynessHalfLife instead of wetnessHalfLife
        {
            ClassNode cn = readClass(m.get(cPd));
            FieldNode df = findField(cn, "drynessHalfLife");
            boolean done = (df.access & Opcodes.ACC_FINAL) == 0;
            if (!done) {
                df.access &= ~Opcodes.ACC_FINAL;
                MethodNode acc = findMethod(cn, "acceptDirectivesFrom", null);
                String targetLam = null;
                boolean sawDry = false;
                for (AbstractInsnNode n : acc.instructions) {
                    if (n instanceof LdcInsnNode ldc && "drynessHalflife".equals(ldc.cst)) sawDry = true;
                    if (sawDry && n instanceof InvokeDynamicInsnNode ind) {
                        for (Object a : ind.bsmArgs) {
                            if (a instanceof Handle h && h.getOwner().equals(cn.name)) {
                                targetLam = h.getName();
                                break;
                            }
                        }
                        break;
                    }
                }
                if (targetLam == null) throw new IllegalStateException("drynessHalflife lambda not found");
                MethodNode lm = findMethod(cn, targetLam, "(F)V");
                boolean fixed = false;
                for (AbstractInsnNode n : lm.instructions) {
                    if (isFieldInsn(n, Opcodes.PUTFIELD, cn.name, "wetnessHalfLife", "F")) {
                        ((FieldInsnNode) n).name = "drynessHalfLife";
                        fixed = true;
                    }
                }
                if (!fixed) throw new IllegalStateException("drynessHalflife PUTFIELD not found");
            }
            res.record(cPd, done ? null : writeClass(cn), done);
        }

        // 3l. LegacyIdMap: emerald_block -123 -> 133
        {
            ClassNode cn = readClass(m.get(cLeg));
            MethodNode mn = findMethod(cn, "addLegacyValues", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == -123) {
                    ii.setOpcode(Opcodes.SIPUSH);
                    ii.operand = 133;
                    done = false;
                    break;
                }
            }
            res.record(cLeg, done ? null : writeClass(cn), done);
        }

        // 3m. MixinGlStateManager_FramebufferBinding: > 128 -> >= 128
        {
            ClassNode cn = readClass(m.get(cGsm));
            MethodNode mn = findMethod(cn, "iris$checkActiveTexture", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IF_ICMPLE) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev instanceof IntInsnNode ii && ii.operand == 128) {
                        jmp.setOpcode(Opcodes.IF_ICMPLT);
                        done = false;
                        break;
                    }
                }
            }
            res.record(cGsm, done ? null : writeClass(cn), done);
        }

        // 3n. VulkanComputePipeline.compile: save/restore original thread name via ThreadLocal (safe across all F_FULL handlers)
        {
            ClassNode cn = readClass(m.get(cVkc));
            boolean done = hasField(cn, "oalgo$prevThreadName");
            if (!done) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    "oalgo$prevThreadName", "Ljava/lang/ThreadLocal;", null, null));
                MethodNode clinit = hasMethod(cn, "<clinit>", "()V")
                    ? findMethod(cn, "<clinit>", "()V")
                    : new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                if (!hasMethod(cn, "<clinit>", "()V")) {
                    clinit.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(clinit);
                }
                InsnList initTl = new InsnList();
                initTl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                initTl.add(new InsnNode(Opcodes.DUP));
                initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                initTl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$prevThreadName", "Ljava/lang/ThreadLocal;"));
                clinit.instructions.insert(initTl);

                MethodNode restore = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$restoreThreadName", "()V", null, null);
                LabelNode lDone = new LabelNode();
                restore.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$prevThreadName", "Ljava/lang/ThreadLocal;"));
                restore.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
                restore.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
                restore.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                restore.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$prevThreadName", "Ljava/lang/ThreadLocal;"));
                restore.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
                restore.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                restore.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                restore.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
                restore.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                restore.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setName", "(Ljava/lang/String;)V", false));
                restore.instructions.add(lDone);
                restore.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
                restore.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(restore);

                MethodNode mn = findMethod(cn, "compile", null);
                int replaced = 0;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setName", "(Ljava/lang/String;)V")) {
                        AbstractInsnNode p1 = prevReal(n); // getfield name
                        AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload 0
                        AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // currentThread
                        AbstractInsnNode nx = nextReal(n);
                        AbstractInsnNode nx2 = nx != null ? nextReal(nx) : null;
                        if (isFieldInsn(p1, Opcodes.GETFIELD, cn.name, "name", "Ljava/lang/String;")
                                && p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                                && p3 != null
                                && nx instanceof VarInsnNode && nx2 != null && nx2.getOpcode() == Opcodes.LCONST_0) {
                            mn.instructions.remove(p3);
                            mn.instructions.remove(p2);
                            mn.instructions.remove(p1);
                            mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$restoreThreadName", "()V", false));
                            replaced++;
                        }
                    }
                }
                if (replaced == 0) throw new IllegalStateException("VulkanComputePipeline finally setName not found");
                InsnList save = new InsnList();
                save.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$prevThreadName", "Ljava/lang/ThreadLocal;"));
                save.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
                save.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "getName", "()Ljava/lang/String;", false));
                save.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
                mn.instructions.insert(save);
            }
            res.record(cVkc, done ? null : writeClass(cn), done);
        }

        // 3o. GlRenderBackend.createStorageBuffer: clear with GL_R8UI (33330) / GL_UNSIGNED_BYTE (5121) for any size
        {
            ClassNode cn = readClass(m.get(cGlrb));
            MethodNode mn = findMethod(cn, "createStorageBuffer", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESTATIC, "net/irisshaders/iris/gl/IrisRenderSystem", "clearBufferSubData", null)) {
                    for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof LdcInsnNode ldc && Integer.valueOf(33334).equals(ldc.cst)) { ldc.cst = 33330; done = false; }
                        else if (p instanceof LdcInsnNode ldc && Integer.valueOf(5125).equals(ldc.cst)) { ldc.cst = 5121; done = false; }
                        else if (p instanceof IntInsnNode ii && ii.operand == 5125) { ii.operand = 5121; done = false; }
                        if (isMethodCall(p, Opcodes.INVOKESTATIC, "org/lwjgl/opengl/GL43C", "glBindBuffer", null)) break;
                    }
                    break;
                }
            }
            res.record(cGlrb, done ? null : writeClass(cn), done);
        }

        // 3p. CompositeRenderer & ShadowCompositeRenderer: !explicitFlips.containsKey(buffer) instead of getOrDefault(buffer, true)
        for (String cR : new String[]{cComp, cShComp}) {
            ClassNode cn = readClass(m.get(cR));
            MethodNode mn = findMethod(cn, "<init>", null);
            boolean done = containsCall(mn, "it/unimi/dsi/fastutil/ints/Int2BooleanMap", "containsKey");
            if (!done) {
                boolean replaced = false;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/Int2BooleanMap", "getOrDefault", "(IZ)Z")) {
                        AbstractInsnNode prev = prevReal(n); // iconst_1
                        AbstractInsnNode jmp = nextReal(n); // ifeq
                        if (prev != null && prev.getOpcode() == Opcodes.ICONST_1
                                && jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                            mn.instructions.remove(prev);
                            ((MethodInsnNode) n).name = "containsKey";
                            ((MethodInsnNode) n).desc = "(I)Z";
                            j.setOpcode(Opcodes.IFEQ);
                            replaced = true;
                            break;
                        }
                    }
                }
                if (!replaced) throw new IllegalStateException("explicitFlips.getOrDefault not found in " + cR);
            }
            res.record(cR, done ? null : writeClass(cn), done);
        }

        // 3q. CompositeCoreTransformer & CompositeTransformer: vec4(0.0) -> vec4(0.0, 0.0, 1.0, 0.0)
        for (String cT : new String[]{cCtCore, cCt}) {
            ClassNode cn = readClass(m.get(cT));
            MethodNode mn = findMethod(cn, "transform", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("vec4(0.0), vec4(-1.0")) {
                    ldc.cst = s.replace("vec4(0.0), vec4(-1.0", "vec4(0.0, 0.0, 1.0, 0.0), vec4(-1.0");
                    done = false;
                }
            }
            res.record(cT, done ? null : writeClass(cn), done);
        }

        // 3r. UpdateChecker: volatile shouldShowUpdateMessage + null-safe getUpdateLink()
        {
            ClassNode cn = readClass(m.get(cUpd));
            FieldNode f = findField(cn, "shouldShowUpdateMessage");
            boolean volDone = (f.access & Opcodes.ACC_VOLATILE) != 0;
            if (!volDone) f.access |= Opcodes.ACC_VOLATILE;
            MethodNode gl = findMethod(cn, "getUpdateLink", "()Ljava/util/Optional;");
            boolean linkDone = containsCall(gl, "java/util/Optional", "ofNullable");
            if (!linkDone) {
                gl.instructions.clear();
                gl.tryCatchBlocks.clear();
                gl.localVariables = null;
                LabelNode lEmpty = new LabelNode(), lMod = new LabelNode(), lWrap = new LabelNode();
                InsnList il = gl.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "shouldShowUpdateMessage", "Z"));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getUpdateInfo", "()Lnet/irisshaders/iris/UpdateChecker$UpdateInfo;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "usedIrisInstaller", "Z"));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lMod));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$UpdateInfo", "installer", "Ljava/net/URI;"));
                il.add(new JumpInsnNode(Opcodes.GOTO, lWrap));
                il.add(lMod);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{cn.name + "$UpdateInfo"}, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$UpdateInfo", "modDownload", "Ljava/net/URI;"));
                il.add(lWrap);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/net/URI"}));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lEmpty);
                il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
            boolean done = volDone && linkDone;
            res.record(cUpd, done ? null : writeClass(cn), done);
        }

        // 3s. ShaderPackScreen: close prior shaderPackList in init() + null-safe update click in mouseClicked()
        {
            ClassNode cn = readClass(m.get(cSps));
            boolean closeHelper = hasMethod(cn, "oalgo$closePackList", "()V");
            boolean openCompFixed = false;
            if (closeHelper) {
                openCompFixed = true;
                MethodNode openH = findMethod(cn, "oalgo$tryOpenUpdate", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
                for (AbstractInsnNode n : openH.instructions) {
                    if (n instanceof FieldInsnNode fi && fi.owner.equals(cn.name)
                            && (fi.name.equals("updateComponent") || fi.name.equals("developmentComponent"))
                            && !"Lnet/minecraft/network/chat/MutableComponent;".equals(fi.desc)) {
                        fi.desc = "Lnet/minecraft/network/chat/MutableComponent;";
                        openCompFixed = false;
                    }
                }
            }
            if (!closeHelper) {
                MethodNode ch = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$closePackList", "()V", null, null);
                LabelNode lT = new LabelNode(), lE = new LabelNode(), lC = new LabelNode(), lD = new LabelNode();
                InsnList il = ch.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "shaderPackList", "Lnet/irisshaders/iris/gui/element/ShaderPackSelectionList;"));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lD));
                il.add(lT);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "shaderPackList", "Lnet/irisshaders/iris/gui/element/ShaderPackSelectionList;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/gui/element/ShaderPackSelectionList", "close", "()V", false));
                il.add(lE);
                il.add(new JumpInsnNode(Opcodes.GOTO, lD));
                il.add(lC);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/io/IOException"}));
                il.add(new InsnNode(Opcodes.POP));
                il.add(lD);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
                ch.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, "java/io/IOException"));
                cn.methods.add(ch);

                MethodNode init = findMethod(cn, "init", "()V");
                for (AbstractInsnNode n : init.instructions) {
                    if (isFieldInsn(n, Opcodes.PUTFIELD, cn.name, "shaderPackList", null)) {
                        AbstractInsnNode prev = n.getPrevious();
                        while (prev != null && !(prev instanceof TypeInsnNode ti && "net/irisshaders/iris/gui/element/ShaderPackSelectionList".equals(ti.desc))) {
                            prev = prev.getPrevious();
                        }
                        if (prev != null) {
                            // before `aload 0; new ShaderPackSelectionList`
                            AbstractInsnNode al0 = prevReal(prev);
                            InsnList call = new InsnList();
                            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$closePackList", "()V", false));
                            init.instructions.insertBefore(al0 != null ? al0 : prev, call);
                            break;
                        }
                    }
                }

                // mouseClicked: avoid ConfirmLinkScreen(null) NPE + require button==1 + developmentComponent==null + return true
                MethodNode mc = findMethod(cn, "mouseClicked", null);
                MethodNode openH = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$tryOpenUpdate", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z", null, null);
                LabelNode lNo = new LabelNode();
                InsnList ol = openH.instructions;
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "updateComponent", "Lnet/minecraft/network/chat/MutableComponent;"));
                ol.add(new JumpInsnNode(Opcodes.IFNULL, lNo));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "developmentComponent", "Lnet/minecraft/network/chat/MutableComponent;"));
                ol.add(new JumpInsnNode(Opcodes.IFNONNULL, lNo));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "button", "()I", false));
                ol.add(new InsnNode(Opcodes.ICONST_1));
                ol.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNo));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "x", "()D", false));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "font", "Lnet/minecraft/client/gui/Font;"));
                ol.add(new LdcInsnNode("New update available!"));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
                ol.add(new InsnNode(Opcodes.I2D));
                ol.add(new InsnNode(Opcodes.DCMPL));
                ol.add(new JumpInsnNode(Opcodes.IFGE, lNo));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "y", "()D", false));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "height", "I"));
                ol.add(new IntInsnNode(Opcodes.BIPUSH, 10));
                ol.add(new InsnNode(Opcodes.ISUB));
                ol.add(new InsnNode(Opcodes.I2D));
                ol.add(new InsnNode(Opcodes.DCMPL));
                ol.add(new JumpInsnNode(Opcodes.IFLE, lNo));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "y", "()D", false));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "height", "I"));
                ol.add(new InsnNode(Opcodes.I2D));
                ol.add(new InsnNode(Opcodes.DCMPL));
                ol.add(new JumpInsnNode(Opcodes.IFGE, lNo));
                ol.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/Iris", "getUpdateChecker", "()Lnet/irisshaders/iris/UpdateChecker;", false));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/UpdateChecker", "getUpdateLink", "()Ljava/util/Optional;", false));
                ol.add(new InsnNode(Opcodes.ACONST_NULL));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                ol.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/net/URI"));
                ol.add(new VarInsnNode(Opcodes.ASTORE, 2));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ol.add(new JumpInsnNode(Opcodes.IFNULL, lNo));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
                ol.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gui", "Lnet/minecraft/client/gui/Gui;"));
                ol.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/gui/screens/ConfirmLinkScreen"));
                ol.add(new InsnNode(Opcodes.DUP));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 0));
                Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
                Handle lamImpl = new Handle(Opcodes.H_INVOKESPECIAL, cn.name, "lambda$mouseClicked$0", "(Z)V", false);
                // Confirm existing lambda$mouseClicked$0 exists
                if (!hasMethod(cn, "lambda$mouseClicked$0", "(Z)V")) {
                    throw new IllegalStateException("ShaderPackScreen.lambda$mouseClicked$0 missing");
                }
                ol.add(new InvokeDynamicInsnNode("accept", "(L" + cn.name + ";)Lit/unimi/dsi/fastutil/booleans/BooleanConsumer;", bsm,
                    Type.getType("(Z)V"), lamImpl, Type.getType("(Z)V")));
                ol.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ol.add(new InsnNode(Opcodes.ICONST_1));
                ol.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/gui/screens/ConfirmLinkScreen", "<init>", "(Lit/unimi/dsi/fastutil/booleans/BooleanConsumer;Ljava/net/URI;Z)V", false));
                ol.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Gui", "setScreen", "(Lnet/minecraft/client/gui/screens/Screen;)V", false));
                ol.add(new InsnNode(Opcodes.ICONST_1));
                ol.add(new InsnNode(Opcodes.IRETURN));
                ol.add(lNo);
                ol.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                ol.add(new InsnNode(Opcodes.ICONST_0));
                ol.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(openH);

                // Replace mouseClicked body with `if (oalgo$tryOpenUpdate(event)) return true; return super.mouseClicked(event, bl2);`
                mc.instructions.clear();
                mc.tryCatchBlocks.clear();
                mc.localVariables = null;
                LabelNode lSup = new LabelNode();
                InsnList mcl = mc.instructions;
                mcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mcl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mcl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$tryOpenUpdate", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z", false));
                mcl.add(new JumpInsnNode(Opcodes.IFEQ, lSup));
                mcl.add(new InsnNode(Opcodes.ICONST_1));
                mcl.add(new InsnNode(Opcodes.IRETURN));
                mcl.add(lSup);
                mcl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mcl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mcl.add(new VarInsnNode(Opcodes.ILOAD, 2));
                mcl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "mouseClicked", mc.desc, false));
                mcl.add(new InsnNode(Opcodes.IRETURN));
            }
            boolean done = closeHelper && openCompFixed;
            res.record(cSps, done ? null : writeClass(cn), done);
        }

        // 3t. ProfileSet.parse: remove dependency from parents in finally
        {
            ClassNode cn = readClass(m.get(cProf));
            MethodNode mn = findMethod(cn, "parse", null);
            boolean done = false;
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if (tcb.type == null) { done = true; break; }
            }
            if (!done) {
                AbstractInsnNode recCall = null, addAll = null;
                int depVar = -1;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, cn.name, "parse", null)) {
                        recCall = n;
                        AbstractInsnNode p = prevReal(n); // optionSet
                        p = p != null ? prevReal(p) : null; // tree
                        p = p != null ? prevReal(p) : null; // parents
                        p = p != null ? prevReal(p) : null; // dependency
                        if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) depVar = v.var;
                        AbstractInsnNode nx = nextReal(n);
                        if (isMethodCall(nx, Opcodes.INVOKEVIRTUAL, null, "addAll", null)) addAll = nx;
                        break;
                    }
                }
                if (recCall == null || addAll == null || depVar == -1) throw new IllegalStateException("ProfileSet.parse recursion not found");
                AbstractInsnNode startNode = recCall;
                // Find `aload builder` before `aload dependency`
                while (startNode != null && !(startNode.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) startNode).var != depVar
                        && nextReal(startNode) instanceof VarInsnNode vn && vn.var == depVar)) {
                    startNode = startNode.getPrevious();
                }
                if (startNode == null) throw new IllegalStateException("ProfileSet.parse builder load not found");
                int tmpEx = maxLocal(mn);
                LabelNode lS = new LabelNode(), lE = new LabelNode(), lH = new LabelNode(), lAfter = new LabelNode();
                mn.instructions.insertBefore(startNode, lS);
                mn.instructions.insert(addAll, lE);
                InsnList fin = new InsnList();
                fin.add(new VarInsnNode(Opcodes.ALOAD, 1));
                fin.add(new VarInsnNode(Opcodes.ALOAD, depVar));
                fin.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
                fin.add(new InsnNode(Opcodes.POP));
                fin.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
                fin.add(lH);
                fin.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
                fin.add(new VarInsnNode(Opcodes.ASTORE, tmpEx));
                fin.add(new VarInsnNode(Opcodes.ALOAD, 1));
                fin.add(new VarInsnNode(Opcodes.ALOAD, depVar));
                fin.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
                fin.add(new InsnNode(Opcodes.POP));
                fin.add(new VarInsnNode(Opcodes.ALOAD, tmpEx));
                fin.add(new InsnNode(Opcodes.ATHROW));
                fin.add(lAfter);
                fin.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                // pop of addAll return follows addAll? check!
                AbstractInsnNode afterAddAll = nextReal(addAll);
                AbstractInsnNode insertAfter = (afterAddAll != null && afterAddAll.getOpcode() == Opcodes.POP) ? afterAddAll : addAll;
                mn.instructions.remove(lE);
                mn.instructions.insert(insertAfter, lE);
                mn.instructions.insert(lE, fin);
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lH, null));
            }
            res.record(cProf, done ? null : writeClass(cn), done);
        }

        // 3u. DHCompatInternal: getRenderDistance() returns chunks consistently; getFarPlane() multiplies * 16
        {
            ClassNode cn = readClass(m.get(cDhc));
            MethodNode grd = findMethod(cn, "getRenderDistance", "()I");
            boolean grdDone = true;
            for (AbstractInsnNode n : grd.instructions) {
                if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 16) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == Opcodes.IMUL) {
                        grd.instructions.remove(n);
                        grd.instructions.remove(nx);
                        grdDone = false;
                        break;
                    }
                }
            }
            MethodNode gfp = findMethod(cn, "getFarPlane", "()F");
            boolean gfpDone = false;
            for (AbstractInsnNode n : gfp.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESTATIC, cn.name, "getRenderDistance", "()I")) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx instanceof IntInsnNode ii && ii.operand == 16) {
                        gfpDone = true;
                    } else {
                        InsnList mul = new InsnList();
                        mul.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                        mul.add(new InsnNode(Opcodes.IMUL));
                        gfp.instructions.insert(n, mul);
                    }
                    break;
                }
            }
            boolean done = grdDone && gfpDone;
            res.record(cDhc, done ? null : writeClass(cn), done);
        }

        // 3v. IrisEntityToTerrainVertexSerializer.serialize: copy src+44,48,52 -> dst+36,40,44 & dst+48 = 0
        {
            ClassNode cn = readClass(m.get(cIet));
            MethodNode mn = findMethod(cn, "serialize", "(JJI)V");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode ldc && Long.valueOf(52L).equals(ldc.cst)) { done = true; break; }
            }
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 6));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
                long[][] fCopies = {{0,0},{4,4},{8,8},{16,16},{20,20}};
                long[][] iCopies = {{12,12},{24,28},{28,32},{36,44},{40,48},{44,52}};
                for (long[] c : fCopies) {
                    emitMemFloat(il, c[0], c[1]);
                }
                for (long[] c : iCopies) {
                    emitMemInt(il, c[0], c[1]);
                }
                // dst+32 = 0 (mc_Entity), dst+48 = 0 (at_midBlock)
                for (long zOff : new long[]{32, 48}) {
                    il.add(new VarInsnNode(Opcodes.LLOAD, 3));
                    il.add(new LdcInsnNode(zOff));
                    il.add(new InsnNode(Opcodes.LADD));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memPutInt", "(JI)V", false));
                }
                il.add(new VarInsnNode(Opcodes.LLOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/IrisVertexFormats", "ENTITY", "Lcom/mojang/blaze3d/vertex/VertexFormat;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/VertexFormat", "getVertexSize", "()I", false));
                il.add(new InsnNode(Opcodes.I2L));
                il.add(new InsnNode(Opcodes.LADD));
                il.add(new VarInsnNode(Opcodes.LSTORE, 1));
                il.add(new VarInsnNode(Opcodes.LLOAD, 3));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/IrisVertexFormats", "TERRAIN", "Lcom/mojang/blaze3d/vertex/VertexFormat;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/VertexFormat", "getVertexSize", "()I", false));
                il.add(new InsnNode(Opcodes.I2L));
                il.add(new InsnNode(Opcodes.LADD));
                il.add(new VarInsnNode(Opcodes.LSTORE, 3));
                il.add(new IincInsnNode(6, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            res.record(cIet, done ? null : writeClass(cn), done);
        }

        return res;
    }

    private static void emitMemFloat(InsnList il, long dstOff, long srcOff) {
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        if (dstOff != 0) { il.add(new LdcInsnNode(dstOff)); il.add(new InsnNode(Opcodes.LADD)); }
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        if (srcOff != 0) { il.add(new LdcInsnNode(srcOff)); il.add(new InsnNode(Opcodes.LADD)); }
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memGetFloat", "(J)F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memPutFloat", "(JF)V", false));
    }

    private static void emitMemInt(InsnList il, long dstOff, long srcOff) {
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        if (dstOff != 0) { il.add(new LdcInsnNode(dstOff)); il.add(new InsnNode(Opcodes.LADD)); }
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        if (srcOff != 0) { il.add(new LdcInsnNode(srcOff)); il.add(new InsnNode(Opcodes.LADD)); }
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memGetInt", "(J)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memPutInt", "(JI)V", false));
    }

    // =========================================================================
    // 4. Sodium-Suite-26.4.jar (outer + nested sodium-neoforge mod jar)
    // =========================================================================
    private static PatchResult runSodiumOuter(ZipFile zf) throws IOException {
        PatchResult res = new PatchResult();
        String cMsg = "net/caffeinemc/mods/sodium/client/platform/MessageBox.class";
        String cD3d = "net/caffeinemc/mods/sodium/client/platform/windows/api/d3dkmt/D3DKMT.class";
        String cMod = "net/caffeinemc/mods/sodium/client/compatibility/checks/ModuleScanner.class";
        Map<String, byte[]> m = readEntries(zf, List.of(cMsg, cD3d, cMod));

        // 4a. MessageBox.showMessageBox: SDL3 returns true on success -> flip IFEQ to IFNE
        {
            ClassNode cn = readClass(m.get(cMsg));
            MethodNode mn = findMethod(cn, "showMessageBox", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKESTATIC, "org/lwjgl/sdl/SDLMessageBox", "SDL_ShowMessageBox", null)) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ) {
                        jmp.setOpcode(Opcodes.IFNE);
                        done = false;
                    }
                    break;
                }
            }
            res.record(cMsg, done ? null : writeClass(cn), done);
        }

        // 4b. D3DKMT.queryDriverVersion: close VersionInfo in try/finally
        {
            ClassNode cn = readClass(m.get(cD3d));
            MethodNode mn = findMethod(cn, "queryDriverVersion", "(Ljava/lang/String;)Lnet/caffeinemc/mods/sodium/client/platform/windows/WindowsFileVersion;");
            boolean done = containsCall(mn, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "close");
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lNotNull = new LabelNode(), lTry = new LabelNode(), lEnd1 = new LabelNode(), lEnd2 = new LabelNode(), lCatch = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/Version", "getModuleFileVersion",
                    "(Ljava/lang/String;)Lnet/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNotNull);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo"}, 0, null));
                il.add(lTry);
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "queryFixedFileInfo",
                    "()Lnet/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionFixedFileInfoStruct;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                LabelNode lHaveF = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveF));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "close", "()V", false));
                il.add(lEnd1);
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lHaveF);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionFixedFileInfoStruct"}, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/caffeinemc/mods/sodium/client/platform/windows/WindowsFileVersion", "fromFileVersion",
                    "(Lnet/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionFixedFileInfoStruct;)Lnet/caffeinemc/mods/sodium/client/platform/windows/WindowsFileVersion;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "close", "()V", false));
                il.add(lEnd2);
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lCatch);
                il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo"}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "close", "()V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new InsnNode(Opcodes.ATHROW));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd1, lCatch, null));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lHaveF, lEnd2, lCatch, null));
            }
            res.record(cD3d, done ? null : writeClass(cn), done);
        }

        // 4c. ModuleScanner.findRTSSModuleVersion: close VersionInfo before every return
        {
            ClassNode cn = readClass(m.get(cMod));
            MethodNode mn = findMethod(cn, "findRTSSModuleVersion", "()Lnet/caffeinemc/mods/sodium/client/platform/windows/WindowsFileVersion;");
            boolean done = containsCall(mn, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "close");
            if (!done) {
                int viVar = -1;
                AbstractInsnNode getVi = null;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/Version", "getModuleFileVersion", null)) {
                        getVi = n;
                        AbstractInsnNode st = nextReal(n);
                        if (st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) viVar = v.var;
                        break;
                    }
                }
                if (getVi == null || viVar == -1) throw new IllegalStateException("ModuleScanner VersionInfo not found");
                // Insert close() right before the two ARETURN instructions after getVi (on fixedFileInfo==null and on fromFileVersion)
                List<AbstractInsnNode> rets = new ArrayList<>();
                for (AbstractInsnNode n = getVi; n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ARETURN) rets.add(n);
                }
                // rets: [0] vi==null return null, [1] ffi==null return null, [2] return fromFileVersion
                if (rets.size() == 3) {
                    for (int idx : new int[]{1, 2}) {
                        InsnList cl = new InsnList();
                        cl.add(new VarInsnNode(Opcodes.ALOAD, viVar));
                        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/caffeinemc/mods/sodium/client/platform/windows/api/version/VersionInfo", "close", "()V", false));
                        mn.instructions.insertBefore(rets.get(idx), cl);
                    }
                } else {
                    throw new IllegalStateException("Unexpected ARETURN count in findRTSSModuleVersion: " + rets.size());
                }
            }
            res.record(cMod, done ? null : writeClass(cn), done);
        }
        return res;
    }

    private static PatchResult runSodiumNested(ZipFile zf) throws IOException {
        PatchResult res = new PatchResult();
        String cJob = "net/caffeinemc/mods/sodium/client/render/chunk/compile/executor/ChunkJobTyped.class";
        String cCol = "net/caffeinemc/mods/sodium/client/render/chunk/compile/executor/ChunkJobCollector.class";
        String cArt = "net/caffeinemc/mods/sodium/client/render/chunk/async/AsyncRenderTask.class";
        String cVfr = "net/caffeinemc/mods/sodium/client/render/vertex/VertexFormatRegistryImpl.class";
        String cVsr = "net/caffeinemc/mods/sodium/client/render/vertex/serializers/VertexSerializerRegistryImpl.class";
        String cCvc = "net/caffeinemc/mods/sodium/client/render/chunk/compile/buffers/ChunkVertexConsumer.class";
        String cFru = "net/caffeinemc/mods/sodium/client/render/viewport/frustum/SimpleFrustum.class";
        String cBsp = "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/bsp_tree/BSPSortState.class";
        String cDfr = "net/caffeinemc/mods/sodium/client/render/chunk/compile/pipeline/DefaultFluidRenderer.class";
        String cGfa = "net/caffeinemc/mods/sodium/mixin/core/GlFallbackAllocatorMixin.class";
        String cOpt = "net/caffeinemc/mods/sodium/client/config/structure/StatefulOption.class";
        String cRdx = "net/caffeinemc/mods/sodium/client/util/sorting/RadixSort.class";
        String cFts = "net/caffeinemc/mods/sodium/client/util/FrameTimeStatistics.class";
        String cTab = "me/flashyreese/mods/reeses_sodium_options/client/gui/widget/TabHeaderWidget.class";
        String cSbR = "me/flashyreese/mods/reeses_sodium_options/client/gui/widget/ScrollBarWidget.class";
        String cLs = "net/caffeinemc/mods/sodium/client/world/LevelSlice.class";
        String cUbm = "net/caffeinemc/mods/sodium/client/render/chunk/UniformBufferManager.class";
        String cOcc = "net/caffeinemc/mods/sodium/client/render/chunk/occlusion/OcclusionCuller.class";
        String cTrv = "net/caffeinemc/mods/sodium/client/render/chunk/tree/TraversableTree.class";
        String cCyc = "net/caffeinemc/mods/sodium/client/gui/options/control/CyclingControl$CyclingControlElement.class";
        String cSld = "net/caffeinemc/mods/sodium/client/gui/options/control/SliderControl$SliderControlElement.class";
        String cFc = "me/flashyreese/mods/sodiumextra/client/FrameCounter.class";
        String cBcn = "me/flashyreese/mods/sodiumextra/mixin/render/block/entity/MixinBeaconRenderer.class";
        String cAbgr = "net/caffeinemc/mods/sodium/api/util/ColorABGR.class";
        String cQpp = "net/caffeinemc/mods/sodium/client/render/frapi/render/QuadToPosPipe.class";
        String cBfc = "net/caffeinemc/mods/sodium/client/render/frapi/render/ExtendedBlockModelFeatureRenderer$BufferCache.class";
        String cFri = "net/caffeinemc/mods/sodium/neoforge/render/FluidRendererImpl.class";
        String cDbg = "net/caffeinemc/mods/sodium/mixin/features/gui/hooks/debug/DebugScreenEntryListMixin.class";
        String cDt = "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/trigger/DirectTriggers.class";
        String cSt = "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/trigger/SortTriggering.class";
        String cSrds = "net/caffeinemc/mods/sodium/client/render/chunk/data/SectionRenderDataStorage.class";
        String cSwr = "net/caffeinemc/mods/sodium/client/render/SodiumWorldRenderer.class";
        Map<String, byte[]> m = readEntries(zf, List.of(
            cJob, cCol, cArt, cVfr, cVsr, cCvc, cFru, cBsp, cDfr, cGfa, cOpt, cRdx, cFts,
            cTab, cSbR, cLs, cUbm, cOcc, cTrv, cCyc, cSld, cFc, cBcn, cAbgr, cQpp, cBfc,
            cFri, cDbg, cDt, cSt, cSrds, cSwr
        ));

        // 4.1 ChunkJobTyped.execute: notify consumer.accept(null) on cancelled or null output
        {
            ClassNode cn = readClass(m.get(cJob));
            MethodNode mn = findMethod(cn, "execute", null);
            boolean done = false;
            int nullAccepts = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V")) {
                    if (prevReal(n) != null && prevReal(n).getOpcode() == Opcodes.ACONST_NULL) nullAccepts++;
                }
            }
            if (nullAccepts >= 2) done = true;
            if (!done) {
                List<AbstractInsnNode> earlyRets = new ArrayList<>();
                for (AbstractInsnNode n : mn.instructions) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        AbstractInsnNode pv = prevReal(n);
                        if (pv instanceof JumpInsnNode j && (j.getOpcode() == Opcodes.IFEQ || j.getOpcode() == Opcodes.IFNONNULL)) {
                            earlyRets.add(n);
                        }
                    }
                }
                if (earlyRets.size() != 2) throw new IllegalStateException("ChunkJobTyped.execute expected 2 early returns, got " + earlyRets.size());
                for (AbstractInsnNode ret : earlyRets) {
                    InsnList notify = new InsnList();
                    notify.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    notify.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "consumer", "Ljava/util/function/Consumer;"));
                    notify.add(new InsnNode(Opcodes.ACONST_NULL));
                    notify.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
                    mn.instructions.insertBefore(ret, notify);
                }
            }
            res.record(cJob, done ? null : writeClass(cn), done);
        }

        // 4.2 ChunkJobCollector.onJobFinished: if (result != null) collector.accept(result); finally semaphore.release(1);
        {
            ClassNode cn = readClass(m.get(cCol));
            MethodNode mn = findMethod(cn, "onJobFinished", null);
            boolean done = !mn.tryCatchBlocks.isEmpty();
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lT = new LabelNode(), lE = new LabelNode(), lSkip = new LabelNode(), lC = new LabelNode();
                InsnList il = mn.instructions;
                il.add(lT);
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "collector", "Ljava/util/function/Consumer;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
                il.add(lSkip);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "semaphore", "Ljava/util/concurrent/Semaphore;"));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/Semaphore", "release", "(I)V", false));
                il.add(lE);
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(lC);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "semaphore", "Ljava/util/concurrent/Semaphore;"));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/Semaphore", "release", "(I)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new InsnNode(Opcodes.ATHROW));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, null));
            }
            res.record(cCol, done ? null : writeClass(cn), done);
        }

        // 4.3 AsyncRenderTask: AtomicInteger CAS for state
        {
            ClassNode cn = readClass(m.get(cArt));
            FieldNode st = findField(cn, "state");
            boolean done = "Ljava/util/concurrent/atomic/AtomicInteger;".equals(st.desc);
            if (!done) {
                st.desc = "Ljava/util/concurrent/atomic/AtomicInteger;";
                st.access = (st.access & ~Opcodes.ACC_VOLATILE) | Opcodes.ACC_FINAL;
                MethodNode ctor = findMethod(cn, "<init>", null);
                AbstractInsnNode sp = null;
                for (AbstractInsnNode n : ctor.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V")) { sp = n; break; }
                }
                InsnList initSt = new InsnList();
                initSt.add(new VarInsnNode(Opcodes.ALOAD, 0));
                initSt.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicInteger"));
                initSt.add(new InsnNode(Opcodes.DUP));
                initSt.add(new InsnNode(Opcodes.ICONST_0));
                initSt.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicInteger", "<init>", "(I)V", false));
                initSt.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "state", "Ljava/util/concurrent/atomic/AtomicInteger;"));
                ctor.instructions.insert(sp, initSt);

                MethodNode isC = findMethod(cn, "isCancelled", "()Z");
                isC.instructions.clear();
                LabelNode lF = new LabelNode();
                isC.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                isC.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "state", "Ljava/util/concurrent/atomic/AtomicInteger;"));
                isC.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "get", "()I", false));
                isC.instructions.add(new InsnNode(Opcodes.ICONST_2));
                isC.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lF));
                isC.instructions.add(new InsnNode(Opcodes.ICONST_1));
                isC.instructions.add(new InsnNode(Opcodes.IRETURN));
                isC.instructions.add(lF);
                isC.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                isC.instructions.add(new InsnNode(Opcodes.ICONST_0));
                isC.instructions.add(new InsnNode(Opcodes.IRETURN));

                MethodNode setC = findMethod(cn, "setCancelled", "()V");
                setC.instructions.clear();
                setC.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                setC.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "state", "Ljava/util/concurrent/atomic/AtomicInteger;"));
                setC.instructions.add(new InsnNode(Opcodes.ICONST_2));
                setC.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "set", "(I)V", false));
                setC.instructions.add(new InsnNode(Opcodes.RETURN));

                MethodNode cancelIf = findMethod(cn, "cancelIfNotStarted", "()Z");
                cancelIf.instructions.clear();
                cancelIf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                cancelIf.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "state", "Ljava/util/concurrent/atomic/AtomicInteger;"));
                cancelIf.instructions.add(new InsnNode(Opcodes.ICONST_0));
                cancelIf.instructions.add(new InsnNode(Opcodes.ICONST_2));
                cancelIf.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "compareAndSet", "(II)Z", false));
                cancelIf.instructions.add(new InsnNode(Opcodes.IRETURN));

                MethodNode call = findMethod(cn, "call", "()Ljava/lang/Object;");
                call.instructions.clear();
                LabelNode lRun = new LabelNode();
                call.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "state", "Ljava/util/concurrent/atomic/AtomicInteger;"));
                call.instructions.add(new InsnNode(Opcodes.ICONST_0));
                call.instructions.add(new InsnNode(Opcodes.ICONST_1));
                call.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "compareAndSet", "(II)Z", false));
                call.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRun));
                call.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                call.instructions.add(new InsnNode(Opcodes.ARETURN));
                call.instructions.add(lRun);
                call.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                call.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "runTask", "()Ljava/lang/Object;", false));
                call.instructions.add(new InsnNode(Opcodes.ARETURN));
            }
            res.record(cArt, done ? null : writeClass(cn), done);
        }

        // 4.4 VertexFormatRegistryImpl.allocateGlobalId: double-check inside writeLock()
        {
            ClassNode cn = readClass(m.get(cVfr));
            MethodNode mn = findMethod(cn, "allocateGlobalId", null);
            int getIntCount = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Reference2IntMap", "getInt", null)) getIntCount++;
            }
            boolean done = getIntCount >= 2;
            if (!done) {
                AbstractInsnNode wl = null;
                for (AbstractInsnNode k : mn.instructions) {
                    if (isMethodCall(k, Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "writeLock", "()J")) { wl = nextReal(k); break; }
                }
                if (wl == null || !(wl instanceof VarInsnNode wv)) throw new IllegalStateException("writeLock lstore not found");
                LabelNode lAlloc = new LabelNode();
                InsnList dc = new InsnList();
                dc.add(new VarInsnNode(Opcodes.ALOAD, 0));
                dc.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "descriptions", "Lit/unimi/dsi/fastutil/objects/Reference2IntMap;"));
                dc.add(new VarInsnNode(Opcodes.ALOAD, 1));
                dc.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Reference2IntMap", "getInt", "(Ljava/lang/Object;)I", true));
                dc.add(new VarInsnNode(Opcodes.ISTORE, 2));
                dc.add(new VarInsnNode(Opcodes.ILOAD, 2));
                dc.add(new InsnNode(Opcodes.ICONST_M1));
                dc.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lAlloc));
                dc.add(new VarInsnNode(Opcodes.ALOAD, 0));
                dc.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/util/concurrent/locks/StampedLock;"));
                dc.add(new VarInsnNode(Opcodes.LLOAD, wv.var));
                dc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockWrite", "(J)V", false));
                dc.add(new VarInsnNode(Opcodes.ILOAD, 2));
                dc.add(new InsnNode(Opcodes.IRETURN));
                dc.add(lAlloc);
                dc.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.LONG}, 0, null));
                mn.instructions.insert(wl, dc);
            }
            res.record(cVfr, done ? null : writeClass(cn), done);
        }

        // 4.5 VertexSerializerRegistryImpl.registerSerializer: guard with StampedLock.writeLock()
        {
            ClassNode cn = readClass(m.get(cVsr));
            MethodNode mn = findMethod(cn, "registerSerializer", null);
            boolean done = containsCall(mn, "java/util/concurrent/locks/StampedLock", "writeLock");
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lT = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/util/concurrent/locks/StampedLock;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "writeLock", "()J", false));
                il.add(new VarInsnNode(Opcodes.LSTORE, 4));
                il.add(lT);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cache", "Lit/unimi/dsi/fastutil/longs/Long2ReferenceMap;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "createKey",
                    "(Lcom/mojang/blaze3d/vertex/VertexFormat;Lcom/mojang/blaze3d/vertex/VertexFormat;)J", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ReferenceMap", "put", "(JLjava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(Opcodes.POP));
                il.add(lE);
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/util/concurrent/locks/StampedLock;"));
                il.add(new VarInsnNode(Opcodes.LLOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockWrite", "(J)V", false));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(lC);
                il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
                    cn.name, "com/mojang/blaze3d/vertex/VertexFormat", "com/mojang/blaze3d/vertex/VertexFormat",
                    "net/caffeinemc/mods/sodium/api/vertex/serializer/VertexSerializer", Opcodes.LONG},
                    1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/util/concurrent/locks/StampedLock;"));
                il.add(new VarInsnNode(Opcodes.LLOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockWrite", "(J)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new InsnNode(Opcodes.ATHROW));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, null));
            }
            res.record(cVsr, done ? null : writeClass(cn), done);
        }

        // 4.6 ChunkVertexConsumer: wrap color writes with ColorARGB.toABGR(int)
        {
            ClassNode cn = readClass(m.get(cCvc));
            boolean done = true;
            for (String mName : new String[]{"put", "addQuad", "addFluidQuad"}) {
                MethodNode mn = findMethod(cn, mName, null);
                if (containsCall(mn, "net/caffeinemc/mods/sodium/api/util/ColorARGB", "toABGR")) continue;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isFieldInsn(n, Opcodes.PUTFIELD, "net/caffeinemc/mods/sodium/client/render/chunk/vertex/format/ChunkVertexEncoder$Vertex", "color", "I")) {
                        mn.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "net/caffeinemc/mods/sodium/api/util/ColorARGB", "toABGR", "(I)I", false));
                        done = false;
                        break;
                    }
                }
            }
            res.record(cCvc, done ? null : writeClass(cn), done);
        }

        // 4.7 SimpleFrustum.testSection: also check pz plane (Reverse-Z near plane!)
        {
            ClassNode cn = readClass(m.get(cFru));
            MethodNode mn = findMethod(cn, "testSection", "(FFF)Z");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "pzX", "F")) { done = true; break; }
            }
            if (!done) {
                for (AbstractInsnNode n : mn.instructions) {
                    if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "negNzW", "F")) {
                        AbstractInsnNode fc = nextReal(n); // fcmpl
                        AbstractInsnNode jmp = fc != null ? nextReal(fc) : null; // iflt L_FALSE
                        if (jmp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFLT) {
                            InsnList pz = new InsnList();
                            pz.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            pz.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pzX", "F"));
                            pz.add(new VarInsnNode(Opcodes.FLOAD, 1));
                            pz.add(new InsnNode(Opcodes.FMUL));
                            pz.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            pz.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pzY", "F"));
                            pz.add(new VarInsnNode(Opcodes.FLOAD, 2));
                            pz.add(new InsnNode(Opcodes.FMUL));
                            pz.add(new InsnNode(Opcodes.FADD));
                            pz.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            pz.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pzZ", "F"));
                            pz.add(new VarInsnNode(Opcodes.FLOAD, 3));
                            pz.add(new InsnNode(Opcodes.FMUL));
                            pz.add(new InsnNode(Opcodes.FADD));
                            pz.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            pz.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "negPzW", "F"));
                            pz.add(new InsnNode(Opcodes.FCMPL));
                            pz.add(new JumpInsnNode(Opcodes.IFLT, j.label));
                            mn.instructions.insert(jmp, pz);
                            break;
                        }
                    }
                }
            }
            res.record(cFru, done ? null : writeClass(cn), done);
        }

        // 4.8 BSPSortState: (header & 131071) + fixedIndexOffset AND firstIndex < 0 || firstIndex > 131071
        {
            ClassNode cn = readClass(m.get(cBsp));
            MethodNode dec = findMethod(cn, "decompressWithOffset", null);
            boolean decDone = false;
            for (AbstractInsnNode n : dec.instructions) {
                if (n instanceof LdcInsnNode ldc && Integer.valueOf(131071).equals(ldc.cst)) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == Opcodes.IAND) { decDone = true; break; }
                    // orig: iload header, ldc 131071, iload offset, iadd, iand -> iload header, ldc 131071, iand, iload offset, iadd
                    AbstractInsnNode n2 = nx != null ? nextReal(nx) : null; // iadd
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // iand
                    if (nx instanceof VarInsnNode && n2 != null && n2.getOpcode() == Opcodes.IADD && n3 != null && n3.getOpcode() == Opcodes.IAND) {
                        dec.instructions.remove(n2);
                        dec.instructions.remove(n3);
                        dec.instructions.insert(n, new InsnNode(Opcodes.IAND));
                        dec.instructions.insert(nx, new InsnNode(Opcodes.IADD));
                        break;
                    }
                }
            }
            MethodNode cmp = findMethod(cn, "compressIndexes", "(Lit/unimi/dsi/fastutil/ints/IntArrayList;Z)[I");
            boolean cmpDone = false;
            for (AbstractInsnNode n : cmp.instructions) {
                if (n instanceof LdcInsnNode ldc && Integer.valueOf(131071).equals(ldc.cst)) { cmpDone = true; break; }
                if (n instanceof LdcInsnNode ldc && Integer.valueOf(131072).equals(ldc.cst)) {
                    ldc.cst = 131071;
                    AbstractInsnNode p = prevReal(n); // iload firstIndex
                    AbstractInsnNode j = nextReal(n); // if_icmple L_OK
                    if (p instanceof VarInsnNode v && j instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IF_ICMPLE) {
                        LabelNode lNegOk = new LabelNode();
                        InsnList ng = new InsnList();
                        ng.add(new VarInsnNode(Opcodes.ILOAD, v.var));
                        ng.add(new JumpInsnNode(Opcodes.IFGE, lNegOk));
                        ng.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ng.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntArrayList", "toIntArray", "()[I", false));
                        ng.add(new InsnNode(Opcodes.ARETURN));
                        ng.add(lNegOk);
                        ng.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
                        cmp.instructions.insertBefore(p, ng);
                        // Also rewrite subsequent F_APPEND [I,I] (or F_SAME) frame at jmp.label to F_FULL 8 locals
                        for (AbstractInsnNode f = jmp.label.getNext(); f != null; f = f.getNext()) {
                            if (f instanceof LineNumberNode) continue;
                            if (f instanceof FrameNode fn) {
                                cmp.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                                    "it/unimi/dsi/fastutil/ints/IntArrayList", Opcodes.INTEGER,
                                    "it/unimi/dsi/fastutil/ints/IntArrayList",
                                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                                }, 0, new Object[0]));
                            }
                            break;
                        }
                    }
                    break;
                }
            }
            boolean done = decDone && cmpDone;
            res.record(cBsp, done ? null : writeClass(cn), done);
        }

        // 4.9 DefaultFluidRenderer.render: pass `below` (secondScratchPos) instead of `this.scratchPos` to shouldShowFluidOverlay
        {
            ClassNode cn = readClass(m.get(cDfr));
            MethodNode mn = findMethod(cn, "render", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEINTERFACE, "net/caffeinemc/mods/sodium/client/services/PlatformBlockAccess", "shouldShowFluidOverlay", null)) {
                    AbstractInsnNode p1 = prevReal(n); // aload fluidState
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // getfield scratchPos
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // aload 0
                    if (isFieldInsn(p2, Opcodes.GETFIELD, cn.name, "scratchPos", null)
                            && p3 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                        mn.instructions.remove(p3);
                        ((FieldInsnNode) p2).name = "secondScratchPos";
                        mn.instructions.insertBefore(p2, new VarInsnNode(Opcodes.ALOAD, 0));
                        done = false;
                    }
                    break;
                }
            }
            res.record(cDfr, done ? null : writeClass(cn), done);
        }

        // 4.10 GlFallbackAllocatorMixin: IN_FLIGHT=2 array + call blockAllocator.rotate().run() x2 in close()
        {
            ClassNode cn = readClass(m.get(cGfa));
            boolean done = hasField(cn, "blockAllocator");
            if (!done) {
                // Add @Shadow private TransientBlockAllocator blockAllocator;
                FieldNode fn = new FieldNode(Opcodes.ACC_PRIVATE, "blockAllocator",
                    "Lcom/mojang/renderpearl/backend/util/TransientBlockAllocator;", null, null);
                fn.visibleAnnotations = new ArrayList<>();
                fn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Shadow;"));
                cn.fields.add(fn);

                MethodNode ctor = findMethod(cn, "<init>", "()V");
                for (AbstractInsnNode n : ctor.instructions) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY && "java/lang/Runnable".equals(ti.desc)) {
                        AbstractInsnNode sz = prevReal(n);
                        if (sz != null && sz.getOpcode() == Opcodes.ICONST_1) {
                            ctor.instructions.set(sz, new InsnNode(Opcodes.ICONST_2));
                            break;
                        }
                    }
                }

                MethodNode cl = findMethod(cn, "sodium$close", null);
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : cl.instructions) if (n.getOpcode() == Opcodes.RETURN) ret = n;
                InsnList rot = new InsnList();
                for (int k = 0; k < 2; k++) {
                    rot.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rot.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockAllocator",
                        "Lcom/mojang/renderpearl/backend/util/TransientBlockAllocator;"));
                    rot.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "com/mojang/renderpearl/backend/util/TransientBlockAllocator", "rotate", "()Ljava/lang/Runnable;", false));
                    rot.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
                }
                cl.instructions.insertBefore(ret, rot);
            }
            res.record(cGfa, done ? null : writeClass(cn), done);
        }

        // 4.11 StatefulOption: replace IF_ACMPEQ/IF_ACMPNE with Objects.equals
        {
            ClassNode cn = readClass(m.get(cOpt));
            boolean done = true;
            for (String mName : new String[]{"modifyValue", "resetFromBinding", "getValidatedValue", "hasChanged"}) {
                MethodNode mn = findMethod(cn, mName, null);
                if (containsCall(mn, "java/util/Objects", "equals")) continue;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n instanceof JumpInsnNode jmp && (jmp.getOpcode() == Opcodes.IF_ACMPEQ || jmp.getOpcode() == Opcodes.IF_ACMPNE)) {
                        int newOp = jmp.getOpcode() == Opcodes.IF_ACMPEQ ? Opcodes.IFNE : Opcodes.IFEQ;
                        mn.instructions.insertBefore(jmp, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        jmp.setOpcode(newOp);
                        done = false;
                    }
                }
            }
            res.record(cOpt, done ? null : writeClass(cn), done);
        }

        // 4.12 RadixSort.extractDigit: XOR MSB byte (digit == 3) with 0x80 for signed comparable-int keys
        {
            ClassNode cn = readClass(m.get(cRdx));
            MethodNode mn = findMethod(cn, "extractDigit", "(II)I");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n.getOpcode() == Opcodes.IXOR) { done = true; break; }
            }
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lNotMsb = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                il.add(new InsnNode(Opcodes.IMUL));
                il.add(new InsnNode(Opcodes.IUSHR));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
                il.add(new InsnNode(Opcodes.IAND));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new InsnNode(Opcodes.ICONST_3));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNotMsb));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
                il.add(new InsnNode(Opcodes.IXOR));
                il.add(lNotMsb);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
                il.add(new InsnNode(Opcodes.IRETURN));
            }
            res.record(cRdx, done ? null : writeClass(cn), done);
        }

        // 4.13 FrameTimeStatistics.compute: copyMostRecentSamples(heap, 0, window) instead of overwriting partially popped heap
        {
            ClassNode cn = readClass(m.get(cFts));
            MethodNode mn = findMethod(cn, "compute", null);
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, cn.name, "copyMostRecentSamples", "([JII)V")) {
                    AbstractInsnNode p1 = prevReal(n); // isub (window - currentWindow)
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // iload currentWindow
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // iload window
                    AbstractInsnNode p4 = p3 != null ? prevReal(p3) : null; // iload currentWindow
                    if (p1 != null && p1.getOpcode() == Opcodes.ISUB && p2 instanceof VarInsnNode && p3 instanceof VarInsnNode && p4 instanceof VarInsnNode) {
                        mn.instructions.remove(p1);
                        mn.instructions.remove(p2);
                        mn.instructions.set(p4, new InsnNode(Opcodes.ICONST_0));
                        done = false;
                    }
                    break;
                }
            }
            res.record(cFts, done ? null : writeClass(cn), done);
        }

        // 4.14 TabHeaderWidget.drawScrollingString [RSO]: normalize argb color at entry so both overflow lambdas get alpha 0xFF
        {
            ClassNode cn = readClass(m.get(cTab));
            MethodNode mn = findMethod(cn, "drawScrollingString", null);
            AbstractInsnNode first = firstReal(mn.instructions);
            boolean done = first instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 5;
            if (!done) {
                InsnList norm = new InsnList();
                // color = color | (((color >>> 24) - 1) >> 31) << 24;
                norm.add(new VarInsnNode(Opcodes.ILOAD, 5));
                norm.add(new VarInsnNode(Opcodes.ILOAD, 5));
                norm.add(new IntInsnNode(Opcodes.BIPUSH, 24));
                norm.add(new InsnNode(Opcodes.IUSHR));
                norm.add(new InsnNode(Opcodes.ICONST_1));
                norm.add(new InsnNode(Opcodes.ISUB));
                norm.add(new IntInsnNode(Opcodes.BIPUSH, 31));
                norm.add(new InsnNode(Opcodes.ISHR));
                norm.add(new IntInsnNode(Opcodes.BIPUSH, 24));
                norm.add(new InsnNode(Opcodes.ISHL));
                norm.add(new InsnNode(Opcodes.IOR));
                norm.add(new VarInsnNode(Opcodes.ISTORE, 5));
                mn.instructions.insert(norm);
            }
            res.record(cTab, done ? null : writeClass(cn), done);
        }

        // 4.15 ScrollBarWidget [RSO]: SDL3 button==1 check in mouseClicked/mouseDragged + trackSize & div0 guard in updateThumbLocation
        {
            ClassNode cn = readClass(m.get(cSbR));
            boolean done = true;
            MethodNode mc = findMethod(cn, "mouseClicked", null);
            if (!containsCall(mc, "net/minecraft/client/input/MouseButtonEvent", "button")) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "button", "()I", false));
                g.add(new InsnNode(Opcodes.ICONST_1));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lOk));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.IRETURN));
                g.add(lOk);
                g.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mc.instructions.insert(g);
                done = false;
            }
            MethodNode md = findMethod(cn, "mouseDragged", null);
            if (!containsCall(md, "net/minecraft/client/input/MouseButtonEvent", "button")) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "button", "()I", false));
                g.add(new InsnNode(Opcodes.ICONST_1));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lOk));
                g.add(new InsnNode(Opcodes.ICONST_0));
                g.add(new InsnNode(Opcodes.IRETURN));
                g.add(lOk);
                g.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                md.instructions.insert(g);
                done = false;
            }
            MethodNode ut = findMethod(cn, "updateThumbLocation", "()V");
            if (!containsCall(ut, "java/lang/Math", "max")) {
                // Replace `visibleAreaLength - scrollThumbLength` with `Math.max(0, trackSize - scrollThumbLength)` + guard contentLength/maxContentOffset <= 0
                for (AbstractInsnNode n : ut.instructions) {
                    if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "visibleAreaLength", "I")) {
                        AbstractInsnNode n1 = nextReal(n); // iload scrollThumbLength
                        AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // isub
                        if (n1 instanceof VarInsnNode && n2 != null && n2.getOpcode() == Opcodes.ISUB) {
                            AbstractInsnNode p0 = prevReal(n); // aload 0
                            ut.instructions.remove(p0);
                            ut.instructions.set(n, new VarInsnNode(Opcodes.ILOAD, 1)); // trackSize
                            InsnList mx = new InsnList();
                            mx.add(new InsnNode(Opcodes.ICONST_0));
                            mx.add(new InsnNode(Opcodes.SWAP));
                            mx.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                            ut.instructions.insert(n2, mx);
                            done = false;
                            break;
                        }
                    }
                }
            }
            res.record(cSbR, done ? null : writeClass(cn), done);
        }

        // 4.16 LevelSlice.reset: loop to SECTION_ARRAY_SIZE (27) + clear modelMapArrays
        {
            ClassNode cn = readClass(m.get(cLs));
            MethodNode mn = findMethod(cn, "reset", "()V");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "modelMapArrays", null)) { done = true; break; }
            }
            if (!done) {
                for (AbstractInsnNode n : mn.instructions) {
                    if (n.getOpcode() == Opcodes.ICONST_3) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) {
                            mn.instructions.set(n, new IntInsnNode(Opcodes.BIPUSH, 27));
                            break;
                        }
                    }
                }
                for (AbstractInsnNode n : mn.instructions) {
                    if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "blockEntityRenderDataArrays", null)) {
                        AbstractInsnNode n1 = nextReal(n); // iload idx
                        AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // aconst_null
                        AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // aastore
                        if (n1 instanceof VarInsnNode vi && n3 != null && n3.getOpcode() == Opcodes.AASTORE) {
                            InsnList mm = new InsnList();
                            mm.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            mm.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "modelMapArrays", "[Lnet/caffeinemc/mods/sodium/client/services/SodiumModelDataContainer;"));
                            mm.add(new VarInsnNode(Opcodes.ILOAD, vi.var));
                            mm.add(new InsnNode(Opcodes.ACONST_NULL));
                            mm.add(new InsnNode(Opcodes.AASTORE));
                            mn.instructions.insert(n3, mm);
                            break;
                        }
                    }
                }
            }
            res.record(cLs, done ? null : writeClass(cn), done);
        }

        // 4.17 UniformBufferManager: fadeInTime <= 0 / NaN / overflow -> 1.0e9F (never 0.0F or +Infinity)
        //      and writeMeshTimes forces time = -1 when chunkSectionFadeInTime <= 0 so frame 0 renders at fade=1.0
        {
            ClassNode cn = readClassExpanded(m.get(cUbm));
            MethodNode fadeInv = findMethodOrNull(cn, "oalgo$fadeInv", "(D)F");
            boolean fadeInvFixed = false;
            if (fadeInv != null) {
                boolean hasCap = false, hasFcmpg = false, hasIfle = false, hasFconst0 = false;
                for (AbstractInsnNode n : fadeInv.instructions) {
                    if (n instanceof LdcInsnNode ldc && Float.valueOf(1.0e9F).equals(ldc.cst)) hasCap = true;
                    if (n.getOpcode() == Opcodes.FCMPG) hasFcmpg = true;
                    if (n.getOpcode() == Opcodes.IFLE) hasIfle = true;
                    if (n.getOpcode() == Opcodes.FCONST_0) hasFconst0 = true;
                }
                fadeInvFixed = hasCap && hasFcmpg && hasIfle && !hasFconst0;
            }
            MethodNode upd = findMethod(cn, "update", null);
            boolean updCallsFadeInv = containsCall(upd, cn.name, "oalgo$fadeInv");
            boolean hasFadeDisabled = hasMethod(cn, "oalgo$isFadeDisabled", "()Z");
            MethodNode wmt = findMethod(cn, "writeMeshTimes", "(III)V");
            boolean wmtGuarded = containsCall(wmt, cn.name, "oalgo$isFadeDisabled");
            boolean done = fadeInvFixed && updCallsFadeInv && hasFadeDisabled && wmtGuarded;
            if (!done) {
                if (!fadeInvFixed) {
                    if (fadeInv == null) {
                        fadeInv = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$fadeInv", "(D)F", null, null);
                        cn.methods.add(fadeInv);
                    } else {
                        fadeInv.instructions.clear();
                        fadeInv.tryCatchBlocks.clear();
                        fadeInv.localVariables = null;
                    }
                    LabelNode lPos = new LabelNode();
                    LabelNode lRet = new LabelNode();
                    InsnList il = fadeInv.instructions;
                    il.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    il.add(new InsnNode(Opcodes.DCONST_0));
                    il.add(new InsnNode(Opcodes.DCMPL));
                    il.add(new JumpInsnNode(Opcodes.IFGT, lPos));
                    il.add(new LdcInsnNode(1.0e9F));
                    il.add(new InsnNode(Opcodes.FRETURN));
                    il.add(lPos);
                    il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.DOUBLE}, 0, new Object[0]));
                    il.add(new InsnNode(Opcodes.DCONST_1));
                    il.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    il.add(new LdcInsnNode(1000.0));
                    il.add(new InsnNode(Opcodes.DMUL));
                    il.add(new InsnNode(Opcodes.DDIV));
                    il.add(new InsnNode(Opcodes.D2F));
                    il.add(new VarInsnNode(Opcodes.FSTORE, 2));
                    il.add(new VarInsnNode(Opcodes.FLOAD, 2));
                    il.add(new LdcInsnNode(1.0e9F));
                    il.add(new InsnNode(Opcodes.FCMPG));
                    il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
                    il.add(new LdcInsnNode(1.0e9F));
                    il.add(new InsnNode(Opcodes.FRETURN));
                    il.add(lRet);
                    il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.DOUBLE, Opcodes.FLOAT}, 0, new Object[0]));
                    il.add(new VarInsnNode(Opcodes.FLOAD, 2));
                    il.add(new InsnNode(Opcodes.FRETURN));
                }

                if (!updCallsFadeInv) {
                    boolean replaced = false;
                    for (AbstractInsnNode n : upd.instructions) {
                        if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Options", "chunkSectionFadeInTime", null)) {
                            AbstractInsnNode start = n;
                            while (start != null && start.getOpcode() != Opcodes.DCONST_1) start = start.getPrevious();
                            AbstractInsnNode end = n;
                            while (end != null && end.getOpcode() != Opcodes.D2F) end = end.getNext();
                            if (start != null && end != null) {
                                for (AbstractInsnNode c = n; c != end && c != null; ) {
                                    AbstractInsnNode nx = c.getNext();
                                    if (c instanceof LdcInsnNode ldc && Double.valueOf(1000.0).equals(ldc.cst)) upd.instructions.remove(c);
                                    else if (c.getOpcode() == Opcodes.DMUL || c.getOpcode() == Opcodes.DDIV) upd.instructions.remove(c);
                                    c = nx;
                                }
                                upd.instructions.remove(start);
                                upd.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fadeInv", "(D)F", false));
                                replaced = true;
                                break;
                            }
                        }
                    }
                    if (!replaced) throw new IllegalStateException("UniformBufferManager fadeInTime pattern not found");
                }

                if (!hasFadeDisabled) {
                    MethodNode fd = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isFadeDisabled", "()Z", null, null);
                    LabelNode lFalse = new LabelNode();
                    InsnList fil = fd.instructions;
                    fil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                    fil.add(new VarInsnNode(Opcodes.ASTORE, 0));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    fil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    fil.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "options", "Lnet/minecraft/client/Options;"));
                    fil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    fil.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "options", "Lnet/minecraft/client/Options;"));
                    fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Options", "chunkSectionFadeInTime", "()Lnet/minecraft/client/OptionInstance;", false));
                    fil.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    fil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/OptionInstance", "get", "()Ljava/lang/Object;", false));
                    fil.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    fil.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Double"));
                    fil.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                    fil.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    fil.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
                    fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
                    fil.add(new InsnNode(Opcodes.DCONST_0));
                    fil.add(new InsnNode(Opcodes.DCMPL));
                    fil.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
                    fil.add(new InsnNode(Opcodes.ICONST_1));
                    fil.add(new InsnNode(Opcodes.IRETURN));
                    fil.add(lFalse);
                    fil.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
                    fil.add(new InsnNode(Opcodes.ICONST_0));
                    fil.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(fd);
                }

                if (!wmtGuarded) {
                    LabelNode lKeep = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    g.add(new JumpInsnNode(Opcodes.IFLT, lKeep));
                    g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isFadeDisabled", "()Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));
                    g.add(new InsnNode(Opcodes.ICONST_M1));
                    g.add(new VarInsnNode(Opcodes.ISTORE, 3));
                    g.add(lKeep);
                    g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
                    wmt.instructions.insertBefore(wmt.instructions.getFirst(), g);
                }
            }
            res.record(cUbm, done ? null : writeClass(cn), done);
        }

        // 4.18 OcclusionCuller.init: swap outOfWorldDirection 0 <-> 1
        {
            ClassNode cn = readClass(m.get(cOcc));
            MethodNode mn = findMethod(cn, "init", null);
            boolean done = false;
            List<AbstractInsnNode> dirs = new ArrayList<>();
            for (AbstractInsnNode n : mn.instructions) {
                if (isFieldInsn(n, Opcodes.PUTFIELD, cn.name, "outOfWorldDirection", "I")) {
                    dirs.add(prevReal(n));
                }
            }
            if (dirs.size() == 2) {
                int a = dirs.get(0).getOpcode(), b = dirs.get(1).getOpcode();
                if (a == Opcodes.ICONST_0 && b == Opcodes.ICONST_1) {
                    mn.instructions.set(dirs.get(0), new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(dirs.get(1), new InsnNode(Opcodes.ICONST_0));
                    done = false;
                } else if (a == Opcodes.ICONST_1 && b == Opcodes.ICONST_0) {
                    done = true;
                } else {
                    throw new IllegalStateException("Unexpected outOfWorldDirection opcodes: " + a + ", " + b);
                }
            }
            res.record(cOcc, done ? null : writeClass(cn), done);
        }

        // 4.19 TraversableTree.testChild: guard distance check with `if (visible && (inside & 2) == 0)`
        {
            ClassNode cn = readClass(m.get(cTrv));
            MethodNode mn = findMethod(cn, "testChild", null);
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n.getOpcode() == Opcodes.ICONST_2 && nextReal(n) != null && nextReal(n).getOpcode() == Opcodes.IAND) {
                    AbstractInsnNode p = prevReal(n); // iload inside
                    AbstractInsnNode pp = p != null ? prevReal(p) : null;
                    if (pp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ && prevReal(pp) instanceof VarInsnNode) {
                        done = true;
                        break;
                    }
                    AbstractInsnNode iand = nextReal(n);
                    AbstractInsnNode ifne = iand != null ? nextReal(iand) : null;
                    if (p instanceof VarInsnNode && ifne instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNE) {
                        // Find local var for `visible` from `iload visible; ifeq` at end (`if (visible) this.traverse`)
                        int visVar = -1;
                        for (AbstractInsnNode k = ifne; k != null; k = k.getNext()) {
                            if (isMethodCall(k, Opcodes.INVOKEVIRTUAL, cn.name, "traverse", null)) {
                                AbstractInsnNode b = k;
                                while (b != null && b.getOpcode() != Opcodes.IFEQ) b = b.getPrevious();
                                if (b != null && prevReal(b) instanceof VarInsnNode vv && vv.getOpcode() == Opcodes.ILOAD) {
                                    visVar = vv.var;
                                }
                                break;
                            }
                        }
                        if (visVar == -1) throw new IllegalStateException("TraversableTree visible var not found");
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ILOAD, visVar));
                        g.add(new JumpInsnNode(Opcodes.IFEQ, jmp.label));
                        mn.instructions.insertBefore(p, g);
                    }
                    break;
                }
            }
            res.record(cTrv, done ? null : writeClass(cn), done);
        }

        // 4.20 CyclingControlElement.cycleControl: break when currentIndex == startIndex
        {
            ClassNode cn = readClass(m.get(cCyc));
            MethodNode mn = findMethod(cn, "cycleControl", "(Z)V");
            boolean done = false;
            int ifEqTarget = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, null, "isValueAllowed", null)) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode && j.getOpcode() == Opcodes.IFNE) { done = true; break; }
                    if (j instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ) {
                        // find currentIndex and startIndex from preceding loop
                        int startVar = -1, curVar = -1;
                        for (AbstractInsnNode k = mn.instructions.getFirst(); k != j; k = k.getNext()) {
                            if (k instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && startVar == -1) startVar = v.var;
                            else if (k instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && curVar == -1) curVar = v.var;
                        }
                        if (startVar == -1 || curVar == -1) throw new IllegalStateException("CyclingControl vars not found");
                        LabelNode lBreak = new LabelNode();
                        InsnList chk = new InsnList();
                        chk.add(new JumpInsnNode(Opcodes.IFNE, lBreak));
                        chk.add(new VarInsnNode(Opcodes.ILOAD, curVar));
                        chk.add(new VarInsnNode(Opcodes.ILOAD, startVar));
                        chk.add(new JumpInsnNode(Opcodes.IF_ICMPNE, jmp.label));
                        chk.add(lBreak);
                        chk.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.insert(j, chk);
                        mn.instructions.remove(j);
                        ifEqTarget = 1;
                    }
                    break;
                }
            }
            if (!done && ifEqTarget == 0) throw new IllegalStateException("CyclingControl isValueAllowed not found");
            res.record(cCyc, done ? null : writeClass(cn), done);
        }

        // 4.21 SliderControlElement.getThumbPositionForValue: return 0.0 when max <= min
        {
            ClassNode cn = readClass(m.get(cSld));
            MethodNode mn = findMethod(cn, "getThumbPositionForValue", "(I)D");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IF_ICMPGT) {
                    AbstractInsnNode pv = prevReal(n);
                    if (pv != null && pv.getOpcode() == Opcodes.ILOAD) { done = true; break; }
                }
            }
            if (!done) {
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEINTERFACE, "net/caffeinemc/mods/sodium/api/config/option/SteppedValidator", "max", "()I")) {
                        AbstractInsnNode st = nextReal(n); // istore max
                        if (st instanceof VarInsnNode vm && vm.getOpcode() == Opcodes.ISTORE) {
                            int minVar = vm.var - 1;
                            LabelNode lOk = new LabelNode();
                            InsnList g = new InsnList();
                            g.add(new VarInsnNode(Opcodes.ILOAD, vm.var));
                            g.add(new VarInsnNode(Opcodes.ILOAD, minVar));
                            g.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lOk));
                            g.add(new InsnNode(Opcodes.DCONST_0));
                            g.add(new InsnNode(Opcodes.DRETURN));
                            g.add(lOk);
                            g.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{
                                "net/caffeinemc/mods/sodium/api/config/option/SteppedValidator", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
                            mn.instructions.insert(st, g);
                            break;
                        }
                    }
                }
            }
            res.record(cSld, done ? null : writeClass(cn), done);
        }

        // 4.22 FrameCounter [Sodium Extra]: guard totalNanos <= 0 / avgDelta <= 0
        {
            ClassNode cn = readClass(m.get(cFc));
            boolean done = hasMethod(cn, "oalgo$safeFps", "(JD)D");
            if (!done) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeFps", "(JD)D", null, null);
                LabelNode lOk = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.DCONST_0));
                h.instructions.add(new InsnNode(Opcodes.DCMPL));
                h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lOk));
                h.instructions.add(new InsnNode(Opcodes.DCONST_0));
                h.instructions.add(new InsnNode(Opcodes.DRETURN));
                h.instructions.add(lOk);
                h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                h.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
                h.instructions.add(new InsnNode(Opcodes.L2D));
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.DDIV));
                h.instructions.add(new InsnNode(Opcodes.DRETURN));
                cn.methods.add(h);

                for (String mName : new String[]{"onFrame", "computeSmoothFpsFromRecentFrames", "computePercentileLow"}) {
                    MethodNode mn = findMethod(cn, mName, null);
                    for (AbstractInsnNode n : mn.instructions) {
                        if (n.getOpcode() == Opcodes.DDIV) {
                            // Stack: (double num, double denom) -> wait: if num is double from l2d or ldc 1.0E9, convert via tiny helper (DD)D!
                            if (!hasMethod(cn, "oalgo$safeDiv", "(DD)D")) {
                                MethodNode sd = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeDiv", "(DD)D", null, null);
                                LabelNode lD = new LabelNode();
                                sd.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                                sd.instructions.add(new InsnNode(Opcodes.DCONST_0));
                                sd.instructions.add(new InsnNode(Opcodes.DCMPL));
                                sd.instructions.add(new JumpInsnNode(Opcodes.IFGT, lD));
                                sd.instructions.add(new InsnNode(Opcodes.DCONST_0));
                                sd.instructions.add(new InsnNode(Opcodes.DRETURN));
                                sd.instructions.add(lD);
                                sd.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                                sd.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
                                sd.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                                sd.instructions.add(new InsnNode(Opcodes.DDIV));
                                sd.instructions.add(new InsnNode(Opcodes.DRETURN));
                                cn.methods.add(sd);
                            }
                            mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeDiv", "(DD)D", false));
                        }
                    }
                }
            }
            res.record(cFc, done ? null : writeClass(cn), done);
        }

        // 4.23 MixinBeaconRenderer.modifyMaxY [Sodium Extra]: null-check level + skip when maxY <= 0
        {
            ClassNode cn = readClass(m.get(cBcn));
            MethodNode mn = findMethod(cn, "modifyMaxY", null);
            boolean done = !containsCall(mn, "java/util/Objects", "requireNonNull");
            if (!done) {
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
                        // Replace requireNonNull + checkcast + getMaxY + lastSegment isub with safe check
                        AbstractInsnNode cc = nextReal(n); // checkcast ClientLevel
                        AbstractInsnNode gm = cc != null ? nextReal(cc) : null; // getMaxY
                        AbstractInsnNode ll = gm != null ? nextReal(gm) : null; // iload lastSegment
                        AbstractInsnNode sub = ll != null ? nextReal(ll) : null; // isub
                        AbstractInsnNode st = sub != null ? nextReal(sub) : null; // istore maxY (5)
                        if (st instanceof VarInsnNode vm && sub != null && sub.getOpcode() == Opcodes.ISUB) {
                            LabelNode lHaveLvl = new LabelNode(), lCallOrig = new LabelNode();
                            Object[] baseParams = new Object[]{
                                "com/mojang/blaze3d/vertex/PoseStack",
                                "net/minecraft/client/renderer/SubmitNodeCollector",
                                Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                                "com/llamalad7/mixinextras/injector/wrapoperation/Operation"
                            };
                            Object[] withLast = Arrays.copyOf(baseParams, 9);
                            withLast[8] = Opcodes.INTEGER;
                            InsnList g = new InsnList();
                            g.add(new InsnNode(Opcodes.DUP));
                            g.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveLvl));
                            g.add(new InsnNode(Opcodes.POP));
                            g.add(new InsnNode(Opcodes.RETURN));
                            g.add(lHaveLvl);
                            g.add(new FrameNode(Opcodes.F_FULL, 9, withLast, 1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}));
                            mn.instructions.insert(n, g);
                            mn.instructions.remove(n);
                            InsnList mChk = new InsnList();
                            mChk.add(new VarInsnNode(Opcodes.ILOAD, vm.var));
                            LabelNode origL1 = null;
                            for (AbstractInsnNode f = st.getNext(); f != null; f = f.getNext()) {
                                if (f instanceof LabelNode ln && nextReal(ln) != null) {
                                    AbstractInsnNode nxt = f.getNext();
                                    while (nxt instanceof LineNumberNode) nxt = nxt.getNext();
                                    if (nxt instanceof FrameNode fn && fn.type == Opcodes.F_SAME) {
                                        origL1 = ln;
                                        mn.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 8, baseParams, 0, new Object[0]));
                                        break;
                                    }
                                }
                            }
                            if (origL1 == null) throw new IllegalStateException("MixinBeaconRenderer L1 not found");
                            mChk.add(new JumpInsnNode(Opcodes.IFGT, origL1));
                            mChk.add(new InsnNode(Opcodes.RETURN));
                            mn.instructions.insert(st, mChk);
                            break;
                        }
                    }
                }
            }
            res.record(cBcn, done ? null : writeClass(cn), done);
        }

        // 4.24 ColorABGR.pack(float, float, float): 255.0F -> 1.0F
        {
            ClassNode cn = readClass(m.get(cAbgr));
            MethodNode mn = findMethod(cn, "pack", "(FFF)I");
            boolean done = true;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof LdcInsnNode ldc && Float.valueOf(255.0F).equals(ldc.cst)) {
                    mn.instructions.set(n, new InsnNode(Opcodes.FCONST_1));
                    done = false;
                    break;
                }
            }
            res.record(cAbgr, done ? null : writeClass(cn), done);
        }

        // 4.25 QuadToPosPipe.accept: save x, y, z before mutating this.vec
        {
            ClassNode cn = readClass(m.get(cQpp));
            MethodNode mn = findMethod(cn, "accept", "(Lnet/fabricmc/fabric/api/client/renderer/v1/mesh/QuadView;)V");
            boolean done = containsCall(mn, "org/joml/Matrix4fc", "transformPosition");
            if (!done) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new InsnNode(Opcodes.ICONST_4));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "vec", "Lorg/joml/Vector3f;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/fabricmc/fabric/api/client/renderer/v1/mesh/QuadView", "copyPos", "(ILorg/joml/Vector3f;)Lorg/joml/Vector3f;", true));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "matrix", "Lorg/joml/Matrix4fc;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "vec", "Lorg/joml/Vector3f;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/joml/Matrix4fc", "transformPosition", "(Lorg/joml/Vector3f;)Lorg/joml/Vector3f;", true));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "posConsumer", "Ljava/util/function/Consumer;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "vec", "Lorg/joml/Vector3f;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
                il.add(new IincInsnNode(2, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lEnd);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            res.record(cQpp, done ? null : writeClass(cn), done);
        }

        // 4.26 ExtendedBlockModelFeatureRenderer$BufferCache.prepare: clear lastBuffer = null
        {
            ClassNode cn = readClass(m.get(cBfc));
            MethodNode mn = findMethod(cn, "prepare", null);
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isFieldInsn(n, Opcodes.PUTFIELD, cn.name, "lastBuffer", null)) { done = true; break; }
            }
            if (!done) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == Opcodes.RETURN) ret = n;
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastBuffer", "Lcom/mojang/blaze3d/vertex/VertexConsumer;"));
                mn.instructions.insertBefore(ret, il);
            }
            res.record(cBfc, done ? null : writeClass(cn), done);
        }

        // 4.27 FluidRendererImpl.render: avoid duplicate fluidStates.get(fluidState) lookup
        {
            ClassNode cn = readClass(m.get(cFri));
            MethodNode mn = findMethod(cn, "render", null);
            int gets = 0;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/block/FluidStateModelSet", "get", null)) gets++;
            }
            boolean done = gets <= 1;
            if (!done) {
                int modelVar = maxLocal(mn);
                AbstractInsnNode firstGet = null, secondGet = null;
                for (AbstractInsnNode n : mn.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/block/FluidStateModelSet", "get", null)) {
                        if (firstGet == null) firstGet = n;
                        else { secondGet = n; break; }
                    }
                }
                if (firstGet != null && secondGet != null) {
                    InsnList sv = new InsnList();
                    sv.add(new InsnNode(Opcodes.DUP));
                    sv.add(new VarInsnNode(Opcodes.ASTORE, modelVar));
                    mn.instructions.insert(firstGet, sv);
                    AbstractInsnNode p1 = prevReal(secondGet); // aload fluidState
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // getfield fluidStates
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // aload 0
                    if (p1 != null && p2 != null && p3 != null) {
                        mn.instructions.remove(p3);
                        mn.instructions.remove(p2);
                        mn.instructions.remove(p1);
                        mn.instructions.set(secondGet, new VarInsnNode(Opcodes.ALOAD, modelVar));
                    }
                }
            }
            res.record(cFri, done ? null : writeClass(cn), done);
        }

        // 4.28 DebugScreenEntryListMixin: @At("HEAD") -> @At("RETURN") on injectLoadProfile
        {
            ClassNode cn = readClass(m.get(cDbg));
            MethodNode mn = findMethod(cn, "injectLoadProfile", null);
            boolean done = true;
            if (mn.visibleAnnotations != null) {
                for (AnnotationNode an : mn.visibleAnnotations) {
                    if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc) && an.values != null) {
                        for (int i = 0; i < an.values.size() - 1; i += 2) {
                            if ("at".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> lst) {
                                for (Object o : lst) {
                                    if (o instanceof AnnotationNode at && at.values != null) {
                                        for (int j = 0; j < at.values.size() - 1; j += 2) {
                                            if ("value".equals(at.values.get(j)) && "HEAD".equals(at.values.get(j + 1))) {
                                                at.values.set(j + 1, "RETURN");
                                                done = false;
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            res.record(cDbg, done ? null : writeClass(cn), done);
        }

        // 4.29 DirectTriggers: clamp angleCos to [-1,1] (guard denom==0) + unlink only matching node in removeSection
        {
            ClassNode cn = readClass(m.get(cDt));
            MethodNode ac = findMethod(cn, "angleCos", "(DDDDDD)D");
            boolean acDone = hasMethod(cn, "oalgo$safeCos", "(DD)D");
            if (!acDone) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n : ac.instructions) if (n.getOpcode() == Opcodes.DRETURN) ret = n;
                // Add helper oalgo$safeCos(DD)D? Simpler: replace DDIV before DRETURN with oalgo$safeCos(dot, denom)
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeCos", "(DD)D", null, null);
                LabelNode lOk = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.DCONST_0));
                h.instructions.add(new InsnNode(Opcodes.DCMPL));
                h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lOk));
                h.instructions.add(new LdcInsnNode(-1.0)); // trigger immediately
                h.instructions.add(new InsnNode(Opcodes.DRETURN));
                h.instructions.add(lOk);
                h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.DDIV));
                h.instructions.add(new LdcInsnNode(-1.0));
                h.instructions.add(new InsnNode(Opcodes.DCONST_1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
                h.instructions.add(new InsnNode(Opcodes.DRETURN));
                cn.methods.add(h);
                for (AbstractInsnNode n : ac.instructions) {
                    if (n.getOpcode() == Opcodes.DDIV) {
                        ac.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeCos", "(DD)D", false));
                        break;
                    }
                }
            }
            MethodNode rs = findMethod(cn, "removeSection", null);
            boolean rsDone = containsCall(rs, cn.name, "oalgo$unlink");
            if (!rsDone) {
                MethodNode ul = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$unlink",
                    "(DLnet/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/DynamicTopoData;)V", null, null);
                String nodeT = cn.name + "$DirectTriggerData";
                LabelNode lLoop = new LabelNode(), lEnd = new LabelNode(), lNext = new LabelNode(), lPrevNotNull = new LabelNode();
                InsnList il = ul.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "directTriggerSections", "Lit/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap;"));
                il.add(new VarInsnNode(Opcodes.DLOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap", "get", "(D)Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, nodeT));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{nodeT, nodeT}, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, nodeT, "dynamicData", "Lnet/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/DynamicTopoData;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
                // Match! If prev == null: if (cur.next == null) remove(key) else put(key, cur.next)
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lPrevNotNull));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, nodeT, "next", "L" + nodeT + ";"));
                LabelNode lPutHead = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lPutHead));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "directTriggerSections", "Lit/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap;"));
                il.add(new VarInsnNode(Opcodes.DLOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap", "remove", "(D)Ljava/lang/Object;", false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(lPutHead);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "directTriggerSections", "Lit/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap;"));
                il.add(new VarInsnNode(Opcodes.DLOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, nodeT, "next", "L" + nodeT + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap", "put", "(DLjava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(lPrevNotNull);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, nodeT, "next", "L" + nodeT + ";"));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, nodeT, "next", "L" + nodeT + ";"));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(lNext);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, nodeT, "next", "L" + nodeT + ";"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lEnd);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(ul);

                for (AbstractInsnNode n : rs.instructions) {
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/doubles/Double2ObjectRBTreeMap", "remove", "(D)Ljava/lang/Object;")) {
                        AbstractInsnNode gf = prevReal(prevReal(n)); // getfield directTriggerSections
                        AbstractInsnNode al0 = gf != null ? prevReal(gf) : null;
                        AbstractInsnNode nx = nextReal(n); // pop
                        if (gf != null && al0 != null && nx != null && nx.getOpcode() == Opcodes.POP) {
                            rs.instructions.remove(gf);
                            rs.instructions.remove(nx);
                            rs.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 4));
                            rs.instructions.set(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$unlink",
                                "(DLnet/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/DynamicTopoData;)V", false));
                            break;
                        }
                    }
                }
            }
            boolean done = acDone && rsDone;
            res.record(cDt, done ? null : writeClass(cn), done);
        }

        // 4.30 SortTriggering.integrateTranslucentData: remove oldData from gfni when switching to !GFNITriggerEnabled()
        {
            ClassNode cn = readClass(m.get(cSt));
            MethodNode mn = findMethod(cn, "integrateTranslucentData", null);
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, null, "GFNITriggerEnabled", "()Z")) {
                    AbstractInsnNode j = nextReal(n);
                        if (j instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNE) {
                            done = true;
                        } else if (j instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ) {
                            AbstractInsnNode tv = prevReal(n);
                            if (tv instanceof VarInsnNode) {
                                LabelNode lDoGfni = new LabelNode();
                                InsnList g = new InsnList();
                                g.add(new JumpInsnNode(Opcodes.IFNE, lDoGfni));
                                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "gfni",
                                    "Lnet/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/trigger/GFNITriggers;"));
                                g.add(new VarInsnNode(Opcodes.ALOAD, 6)); // pos
                                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/SectionPos", "asLong", "()J", false));
                                g.add(new VarInsnNode(Opcodes.ALOAD, 1)); // oldData
                                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/trigger/GFNITriggers",
                                    "removeSection", "(JLnet/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/TranslucentData;)V", false));
                                g.add(new JumpInsnNode(Opcodes.GOTO, jmp.label));
                                g.add(lDoGfni);
                                g.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                                    cn.name,
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/TranslucentData",
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/TranslucentData",
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/Sorter",
                                    "org/joml/Vector3dc",
                                    "java/util/function/BiConsumer",
                                    "net/minecraft/core/SectionPos",
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/DynamicData",
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/trigger/CameraMovement",
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/trigger/GeometryPlanes",
                                    "net/caffeinemc/mods/sodium/client/render/chunk/translucent_sorting/data/DynamicTopoData"
                                }, 0, new Object[0]));
                                mn.instructions.insert(j, g);
                                mn.instructions.remove(j);
                            }
                        }
                    break;
                }
            }
            res.record(cSt, done ? null : writeClass(cn), done);
        }

        // 4.31 SectionRenderDataStorage.setSharedIndexUsage: guard sharedIndexAllocation != null when newUsage == 0
        {
            ClassNode cn = readClass(m.get(cSrds));
            MethodNode mn = findMethod(cn, "setSharedIndexUsage", "(II)Z");
            boolean done = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, null, "getOffset", "()J")) {
                    AbstractInsnNode p1 = prevReal(n); // getfield sharedIndexAllocation
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload 0
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null;
                    if (p3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO
                            && prevReal(p3) instanceof LdcInsnNode l && Long.valueOf(0L).equals(l.cst)) {
                        done = true;
                    } else if (isFieldInsn(p1, Opcodes.GETFIELD, cn.name, "sharedIndexAllocation", null) && p2 != null) {
                        LabelNode lHave = new LabelNode(), lZeroDone = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sharedIndexAllocation", ((FieldInsnNode) p1).desc));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
                        g.add(new LdcInsnNode(0L));
                        g.add(new JumpInsnNode(Opcodes.GOTO, lZeroDone));
                        g.add(lHave);
                        g.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        mn.instructions.insertBefore(p2, g);
                        InsnList aft = new InsnList();
                        aft.add(lZeroDone);
                        aft.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.LONG}));
                        mn.instructions.insert(n, aft);
                    }
                    break;
                }
            }
            res.record(cSrds, done ? null : writeClass(cn), done);
        }

        // 4.32 SodiumWorldRenderer.scheduleRebuildForChunk: return early if renderSectionManager == null
        {
            ClassNode cn = readClassExpanded(m.get(cSwr));
            FieldNode rsmField = findField(cn, "renderSectionManager");
            MethodNode mn = findMethod(cn, "scheduleRebuildForChunk", "(IIIZ)V");
            AbstractInsnNode i0 = firstReal(mn.instructions);
            AbstractInsnNode i1 = nextReal(i0);
            AbstractInsnNode i2 = nextReal(i1);
            AbstractInsnNode i3 = nextReal(i2);
            boolean done = (i0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)
                && isFieldInsn(i1, Opcodes.GETFIELD, cn.name, "renderSectionManager", rsmField.desc)
                && (i2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNONNULL)
                && (i3 != null && i3.getOpcode() == Opcodes.RETURN);
            if (!done) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "renderSectionManager", rsmField.desc));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lOk);
                g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                    cn.name, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                }, 0, new Object[0]));
                mn.instructions.insertBefore(mn.instructions.getFirst(), g);
            }
            res.record(cSwr, done ? null : writeClass(cn), done);
        }

        return res;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchSlice27 <seedgen|dh|iris|sodium> <check|apply> <jarPath>");
            System.exit(2);
        }
        String target = args[0];
        String mode = args[1];
        Path jarPath = Path.of(args[2]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        PatchResult outerRes;
        byte[] newNestedBytes = null;
        boolean nestedNeedsPatch = false;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            switch (target) {
                case "seedgen" -> outerRes = runSeedGen(zf);
                case "dh" -> outerRes = runDh(zf);
                case "iris" -> outerRes = runIris(zf);
                case "sodium" -> {
                    outerRes = runSodiumOuter(zf);
                    ZipEntry nestedEntry = zf.getEntry(NESTED_SODIUM);
                    if (nestedEntry == null) throw new IllegalStateException("Missing nested " + NESTED_SODIUM);
                    byte[] nestedRaw;
                    try (InputStream in = zf.getInputStream(nestedEntry)) {
                        nestedRaw = in.readAllBytes();
                    }
                    Path tmpN = Files.createTempFile("s27_sod_", ".jar");
                    try {
                        Files.write(tmpN, nestedRaw);
                        PatchResult nRes;
                        try (ZipFile nzf = new ZipFile(tmpN.toFile())) {
                            nRes = runSodiumNested(nzf);
                        }
                        if (!nRes.pending.isEmpty()) {
                            nestedNeedsPatch = true;
                            newNestedBytes = rewriteJarBytes(nestedRaw, nRes.updates);
                            outerRes.updates.put(NESTED_SODIUM, newNestedBytes);
                            for (String p : nRes.pending) outerRes.pending.add("nested:" + p);
                        }
                        outerRes.alreadyPatched += nRes.alreadyPatched;
                    } finally {
                        Files.deleteIfExists(tmpN);
                    }
                }
                default -> throw new IllegalArgumentException("Unknown target: " + target);
            }
        }

        boolean needsPatch = !outerRes.pending.isEmpty() || nestedNeedsPatch;
        if ("check".equals(mode)) {
            System.out.println("SLICE27_" + target.toUpperCase() + "_CHECK=" + (needsPatch ? "NEEDS_PATCH" : "UP_TO_DATE")
                + " pending=" + outerRes.pending.size() + " already=" + outerRes.alreadyPatched);
            if (needsPatch) {
                for (String p : outerRes.pending) System.out.println("  PENDING: " + p);
            }
            System.exit(needsPatch ? 1 : 0);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (!needsPatch) {
            System.out.println("SLICE27_" + target.toUpperCase() + "_APPLY=ALREADY_UP_TO_DATE already=" + outerRes.alreadyPatched);
            System.exit(0);
        }
        Path tmpOut = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s27_tmp");
        rewriteJarFile(jarPath, tmpOut, outerRes.updates);
        Files.move(tmpOut, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        System.out.println("SLICE27_" + target.toUpperCase() + "_APPLY=PATCHED updated=" + outerRes.pending.size() + " already=" + outerRes.alreadyPatched);
    }
}
"""


def compile_java_tool(workdir: Path) -> tuple[Path, str]:
    asm_cp = find_asm_classpath()
    jdk_bin = find_jdk_bin()
    ext = ".exe" if os.name == "nt" else ""
    javac = jdk_bin / f"javac{ext}"
    java = jdk_bin / f"java{ext}"
    src = workdir / "PatchSlice27.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    subprocess.run([str(javac), "-cp", asm_cp, "-d", str(workdir), str(src)], check=True)
    return java, f"{workdir}{os.pathsep}{asm_cp}"


def check_or_apply_dh_shaders(jar_path: Path, apply_mode: bool) -> bool:
    """Returns True if UP_TO_DATE (or patched cleanly)."""
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in DH_SHADERS:
            data = zf.read(name)
            new_data, already = patch_dh_shader(data, name)
            if not already:
                repls[name] = new_data
    if not repls:
        print("SLICE27_DH_SHADERS=UP_TO_DATE")
        return True
    if not apply_mode:
        print(f"SLICE27_DH_SHADERS=NEEDS_PATCH pending={list(repls)}")
        return False
    tmp = jar_path.with_name(jar_path.name + ".s27_shd_tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        for info in zin.infolist():
            data = repls.get(info.filename)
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
                zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
            else:
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
    os.replace(tmp, jar_path)
    print(f"SLICE27_DH_SHADERS=PATCHED updated={list(repls)}")
    return True


def verify_jar_hygiene(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed: {bad}")
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = [
            zi.filename
            for zi in zf.infolist()
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
        ]
    return bad is None, dups, bad_jij


def run_single(java: Path, cp: str, target: str, mode: str, jar_path: Path) -> int:
    rc_java = subprocess.run([str(java), "-cp", cp, "PatchSlice27", target, mode, str(jar_path)]).returncode
    if target == "dh":
        if mode == "check":
            ok_shd = check_or_apply_dh_shaders(jar_path, apply_mode=False)
            return 0 if (rc_java == 0 and ok_shd) else (rc_java if rc_java != 0 else 1)
        elif mode == "apply":
            if rc_java != 0:
                return rc_java
            check_or_apply_dh_shaders(jar_path, apply_mode=True)
            return 0
    return rc_java


def self_test(java: Path, cp: str, target: str, jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix=f"s27_st_{target}_") as td:
        tdir = Path(td)
        a = tdir / f"{target}_a.jar"
        b = tdir / f"{target}_b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc0 = run_single(java, cp, target, "check", a)
        if rc0 != 1:
            print(f"SELF_TEST[{target}] initial check expected rc=1, got rc={rc0}")
            return 1
        assert run_single(java, cp, target, "apply", a) == 0
        sha_a1 = sha256_file(a)
        assert run_single(java, cp, target, "check", a) == 0
        assert run_single(java, cp, target, "apply", a) == 0
        sha_a2 = sha256_file(a)
        idem = sha_a1 == sha_a2
        assert run_single(java, cp, target, "apply", b) == 0
        sha_b = sha256_file(b)
        det = sha_a1 == sha_b
        # Negative test: corrupt empty jar must return non-zero
        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = subprocess.run([str(java), "-cp", cp, "PatchSlice27", target, "check", str(neg_jar)], capture_output=True).returncode != 0
        ok_zip, dups, bad_jij = verify_jar_hygiene(a)
        print(f"SELF_TEST[{target}] IDEM={idem} DET={det} NEG={neg} testzip={'None' if ok_zip else 'BAD'} dups={dups} bad_jij={bad_jij} sha={sha_a1[:16]}")
        if not (idem and det and neg and ok_zip and dups == 0 and not bad_jij):
            return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=("all", "seedgen", "dh", "iris", "sodium"), default="all")
    ap.add_argument("--jar", type=Path, default=None)
    args = ap.parse_args()

    targets = ["seedgen", "dh", "iris", "sodium"] if args.target == "all" else [args.target]
    if args.jar is not None and len(targets) != 1:
        print("--jar requires a single --target", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="s27_javac_") as td:
        java, cp = compile_java_tool(Path(td))
        rc = 0
        for t in targets:
            jp = args.jar if args.jar is not None else DEFAULT_JARS[t]
            if not jp.is_file():
                print(f"JAR not found for {t}: {jp}", file=sys.stderr)
                return 2
            if args.self_test:
                rc |= self_test(java, cp, t, jp)
            elif args.check:
                r = run_single(java, cp, t, "check", jp)
                if r != 0:
                    rc = r
            else:
                r = run_single(java, cp, t, "apply", jp)
                if r != 0:
                    return r
                verify_zip_integrity(jp)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
