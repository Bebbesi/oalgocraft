#!/usr/bin/env python3
"""
v23 Wave 3 Performance Optimization patcher for Cucumber-Suite-26.4.jar (MC 26.4).

Eliminates redundant per-tick BlockEntity NBT/Codec sync packet serialization in
`com.blakebr0.cucumber.helper.TileEntityHelper.dispatchToNearbyPlayers(BlockEntity)`
(2.5% of total Server-thread CPU and 56 MiB/min of NBT/Codec allocations in Superflat
Tech Lab JFR profile `profile_20261223_213935` from a single Mystical Agriculture
Essence Furnace):

- Root cause: `dispatchToNearbyPlayers(BlockEntity)` unconditionally called
  `tile.getUpdatePacket()` (triggering `saveWithFullMetadata` -> `saveAdditional` ->
  `CItemStacksHandler.serialize` -> full MC 26.4 Codec/CompoundTag encoding) BEFORE
  checking whether `level.players()` was empty or whether any `ServerPlayer` was
  within 64 blocks. It also allocated a `List.iterator()` and called `Math.hypot()`
  per player.
- Fix:
  1. `dispatchToNearbyPlayers(BlockEntity)`:
     - Check `level.players().size() == 0` first and return immediately (zero NBT/Codec
       work and zero allocations when no players are in the dimension).
     - Iterate `players` by index (zero iterator allocation) with squared distance
       `dx*dx + dz*dz < 4096.0` (no `Math.hypot`).
     - Lazily construct `tile.getUpdatePacket()` ONLY when the first `ServerPlayer`
       within 64 blocks is found, then reuse that packet for any other nearby players.
  2. `isPlayerNearby(double, double, double, double)`:
     - Replace `Math.hypot(x1 - x2, z1 - z2) < 64.0` with squared distance
       `dx*dx + dz*dz < 4096.0`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes
only (never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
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

TARGET_JAR = "Cucumber-Suite-26.4.jar"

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

public final class PatchCucumberSyncPerf {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS = "com/blakebr0/cucumber/helper/TileEntityHelper.class";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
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
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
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

    private static byte[] patchTileEntityHelper(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode dispatch = findMethod(cn, "dispatchToNearbyPlayers", "(Lnet/minecraft/world/level/block/entity/BlockEntity;)V");
        MethodNode nearby = findMethod(cn, "isPlayerNearby", "(DDDD)Z");
        if (dispatch == null || nearby == null) {
            throw new IllegalStateException("Missing expected methods in TileEntityHelper");
        }

        boolean dispatchPatched = hasMethodCall(dispatch, "java/util/List", "size")
                && !hasMethodCall(dispatch, "java/util/List", "iterator");
        boolean nearbyPatched = !hasMethodCall(nearby, "java/lang/Math", "hypot");
        if (dispatchPatched && nearbyPatched) {
            return null;
        }
        boolean dispatchVanilla = hasMethodCall(dispatch, "java/util/List", "iterator")
                && hasMethodCall(dispatch, "net/minecraft/world/level/block/entity/BlockEntity", "getUpdatePacket");
        if (!dispatchPatched && !dispatchVanilla) {
            throw new IllegalStateException("Unexpected bytecode in TileEntityHelper.dispatchToNearbyPlayers");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: TileEntityHelper");
        }

        // 1. Rewrite dispatchToNearbyPlayers(BlockEntity)
        {
            final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
            final String LVL = "net/minecraft/world/level/Level";
            final String POS = "net/minecraft/core/BlockPos";
            final String PKT = "net/minecraft/network/protocol/Packet";
            final String SP = "net/minecraft/server/level/ServerPlayer";

            InsnList insns = new InsnList();
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lHavePkt = new LabelNode();
            LabelNode lNext = new LabelNode();

            // Level level = tile.getLevel(); if (level == null) return;
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getLevel", "()L" + LVL + ";", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            // List players = level.players(); int size = players.size(); if (size == 0) return;
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "players", "()Ljava/util/List;", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            insns.add(new VarInsnNode(Opcodes.ISTORE, 3));
            insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
            insns.add(new JumpInsnNode(Opcodes.IFLE, lRet));

            // BlockPos pos = tile.getBlockPos(); double bx = pos.getX() + 0.5; double bz = pos.getZ() + 0.5;
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getBlockPos", "()L" + POS + ";", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getX", "()I", false));
            insns.add(new InsnNode(Opcodes.I2D));
            insns.add(new LdcInsnNode(0.5d));
            insns.add(new InsnNode(Opcodes.DADD));
            insns.add(new VarInsnNode(Opcodes.DSTORE, 5));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getZ", "()I", false));
            insns.add(new InsnNode(Opcodes.I2D));
            insns.add(new LdcInsnNode(0.5d));
            insns.add(new InsnNode(Opcodes.DADD));
            insns.add(new VarInsnNode(Opcodes.DSTORE, 7));

            // Packet packet = null; int i = 0;
            insns.add(new InsnNode(Opcodes.ACONST_NULL));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 9));
            insns.add(new InsnNode(Opcodes.ICONST_0));
            insns.add(new VarInsnNode(Opcodes.ISTORE, 10));

            // for (; i < size; i++)
            insns.add(lLoop);
            insns.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                    BE, LVL, "java/util/List", Opcodes.INTEGER, POS, Opcodes.DOUBLE, Opcodes.DOUBLE, PKT, Opcodes.INTEGER
            }, 0, new Object[0]));
            insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
            insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
            insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));

            // Object obj = players.get(i); if (!(obj instanceof ServerPlayer sp)) continue;
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 11));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
            insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, SP));
            insns.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
            insns.add(new TypeInsnNode(Opcodes.CHECKCAST, SP));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

            // double dx = sp.getX() - bx; double dz = sp.getZ() - bz; if (dx*dx + dz*dz >= 4096.0) continue;
            insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "getX", "()D", false));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 5));
            insns.add(new InsnNode(Opcodes.DSUB));
            insns.add(new VarInsnNode(Opcodes.DSTORE, 12));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "getZ", "()D", false));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 7));
            insns.add(new InsnNode(Opcodes.DSUB));
            insns.add(new VarInsnNode(Opcodes.DSTORE, 14));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 12));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 12));
            insns.add(new InsnNode(Opcodes.DMUL));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 14));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 14));
            insns.add(new InsnNode(Opcodes.DMUL));
            insns.add(new InsnNode(Opcodes.DADD));
            insns.add(new LdcInsnNode(4096.0d));
            insns.add(new InsnNode(Opcodes.DCMPG));
            insns.add(new JumpInsnNode(Opcodes.IFGE, lNext));

            // if (packet == null) { packet = tile.getUpdatePacket(); if (packet == null) return; }
            insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
            insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHavePkt));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getUpdatePacket", "()L" + PKT + ";", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 9));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
            insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            insns.add(lHavePkt);
            insns.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
                    BE, LVL, "java/util/List", Opcodes.INTEGER, POS, Opcodes.DOUBLE, Opcodes.DOUBLE, PKT, Opcodes.INTEGER, SP
            }, 0, new Object[0]));
            // sp.connection.send(packet);
            insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
            insns.add(new FieldInsnNode(Opcodes.GETFIELD, SP, "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl", "send", "(L" + PKT + ";)V", false));

            insns.add(lNext);
            insns.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                    BE, LVL, "java/util/List", Opcodes.INTEGER, POS, Opcodes.DOUBLE, Opcodes.DOUBLE, PKT, Opcodes.INTEGER
            }, 0, new Object[0]));
            insns.add(new IincInsnNode(10, 1));
            insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            insns.add(lRet);
            insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{BE}, 0, new Object[0]));
            insns.add(new InsnNode(Opcodes.RETURN));

            dispatch.instructions = insns;
            dispatch.tryCatchBlocks = new ArrayList<>();
            dispatch.localVariables = null;
        }

        // 2. Rewrite isPlayerNearby(double x1, double z1, double x2, double z2) -> squared distance
        {
            InsnList insns = new InsnList();
            LabelNode lFalse = new LabelNode();
            // double dx = x1 - x2; double dz = z1 - z2; return dx*dx + dz*dz < 4096.0;
            insns.add(new VarInsnNode(Opcodes.DLOAD, 0));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 4));
            insns.add(new InsnNode(Opcodes.DSUB));
            insns.add(new InsnNode(Opcodes.DUP2));
            insns.add(new InsnNode(Opcodes.DMUL));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 2));
            insns.add(new VarInsnNode(Opcodes.DLOAD, 6));
            insns.add(new InsnNode(Opcodes.DSUB));
            insns.add(new InsnNode(Opcodes.DUP2));
            insns.add(new InsnNode(Opcodes.DMUL));
            insns.add(new InsnNode(Opcodes.DADD));
            insns.add(new LdcInsnNode(4096.0d));
            insns.add(new InsnNode(Opcodes.DCMPG));
            insns.add(new JumpInsnNode(Opcodes.IFGE, lFalse));
            insns.add(new InsnNode(Opcodes.ICONST_1));
            insns.add(new InsnNode(Opcodes.IRETURN));

            insns.add(lFalse);
            insns.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                    Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
            }, 0, new Object[0]));
            insns.add(new InsnNode(Opcodes.ICONST_0));
            insns.add(new InsnNode(Opcodes.IRETURN));

            nearby.instructions = insns;
            nearby.tryCatchBlocks = new ArrayList<>();
            nearby.localVariables = null;
        }

        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_perf_w3_", ".jar");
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
            System.err.println("Usage: PatchCucumberSyncPerf <check|apply> <jarPath>");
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
            patched = patchTileEntityHelper(raw, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [cucumber]: " + ex.getMessage());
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
        description="v23 Wave 3 performance patcher: lazy BlockEntity sync packet + squared distance in Cucumber TileEntityHelper."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Cucumber-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Cucumber-Suite-26.4.jar to verify.")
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

    with tempfile.TemporaryDirectory(prefix="v23_perf_w3_") as td:
        src = Path(td) / "PatchCucumberSyncPerf.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchCucumberSyncPerf", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
