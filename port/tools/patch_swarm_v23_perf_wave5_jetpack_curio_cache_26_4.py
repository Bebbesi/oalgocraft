#!/usr/bin/env python3
"""
v23 Wave 5 Client FPS Performance Optimization patcher for Cucumber-Suite-26.4.jar (MC 26.4).

Eliminates per-frame Curios inventory scanning in Iron Jetpacks'
`com.blakebr0.ironjetpacks.compat.curios.CuriosCompat.findJetpackCurio(LivingEntity)`
(measured at **1,088 ms / 3.6% of uncapped RTX 5090 client Render thread** in live Spark
profile `VfwniZl00d`, and 368 ms in `VA0M3B7RRm`):

- Root cause: Iron Jetpacks' client HUD overlay calls `JetpackUtils.getEquippedJetpack(player)`
  -> `CuriosCompat.findJetpackCurio(player)` on every single render frame (120-400+ FPS),
  scanning all Curios slot types and allocating `Optional`/`SlotResult`/lambdas hundreds of
  times per second even though the player's equipped curio only changes on game ticks (20 TPS).
- Fix: Adds a leak-free client-side per-tick cache (`WeakReference<LivingEntity>`, `int tickCount`,
  `Optional<ItemStack>`) to `CuriosCompat.findJetpackCurio(LivingEntity)`:
  - Activates ONLY when `entity != null && entity.level().isClientSide()` (zero server-side
    behavior or concurrency impact).
  - Returns the cached `Optional<ItemStack>` on repeat calls within the same `(entity, entity.tickCount)`
    tick (cutting 200-400 full Curios scans/sec down to 20/sec, -90%+).
  - Uses `WeakReference<LivingEntity>` so disconnected `LocalPlayer`/`ClientLevel` instances
    are never pinned in memory.

Preserves prior Wave 3 (`#416`) `TileEntityHelper.dispatchToNearbyPlayers` patch in `Cucumber-Suite-26.4.jar`.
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

public final class PatchJetpackCurioCache {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS = "com/blakebr0/ironjetpacks/compat/curios/CuriosCompat.class";
    private static final String OWNER = "com/blakebr0/ironjetpacks/compat/curios/CuriosCompat";
    private static final String LE = "net/minecraft/world/entity/LivingEntity";
    private static final String OPT = "java/util/Optional";
    private static final String WREF = "java/lang/ref/WeakReference";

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

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchCuriosCompat(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode mn = findMethod(cn, "findJetpackCurio", "(L" + LE + ";)L" + OPT + ";");
        if (mn == null) {
            throw new IllegalStateException("Missing CuriosCompat.findJetpackCurio(LivingEntity)Optional");
        }

        boolean alreadyPatched = hasField(cn, "oalgo$cachedEntity")
                && hasMethodCall(mn, "net/minecraft/world/level/Level", "isClientSide");
        if (alreadyPatched) {
            return null;
        }
        boolean expected = hasMethodCall(mn, OWNER, "findJetpackCurio");
        if (!expected) {
            throw new IllegalStateException("Unexpected bytecode in CuriosCompat.findJetpackCurio(LivingEntity)");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: CuriosCompat.findJetpackCurio");
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cachedEntity", "L" + WREF + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cachedTick", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cachedResult", "L" + OPT + ";", null, null));

        InsnList insns = new InsnList();
        LabelNode lFallback = new LabelNode();
        LabelNode lMiss = new LabelNode();

        // Locals:
        // 0: entity (LivingEntity)
        // 1: tick (INT)
        // 2: ref (WeakReference)
        // 3: cached / result (Optional)

        // if (entity == null || !entity.level().isClientSide()) return findJetpackCurio(entity, null);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LE, "level", "()Lnet/minecraft/world/level/Level;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        // int tick = entity.tickCount;
        // WeakReference ref = oalgo$cachedEntity;
        // if (ref != null && ref.get() == entity && oalgo$cachedTick == tick) {
        //     Optional cached = oalgo$cachedResult;
        //     if (cached != null) return cached;
        // }
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, LE, "tickCount", "I"));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$cachedEntity", "L" + WREF + ";"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lMiss));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$cachedTick", "I"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$cachedResult", "L" + OPT + ";"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // lMiss: compute, cache, return
        insns.add(lMiss);
        insns.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{LE, Opcodes.INTEGER}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "findJetpackCurio",
                "(L" + LE + ";Ljava/util/function/Predicate;)L" + OPT + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new TypeInsnNode(Opcodes.NEW, WREF));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$cachedEntity", "L" + WREF + ";"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$cachedTick", "I"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$cachedResult", "L" + OPT + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // lFallback: server-side or null entity
        insns.add(lFallback);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LE}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "findJetpackCurio",
                "(L" + LE + ";Ljava/util/function/Predicate;)L" + OPT + ";", false));
        insns.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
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
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_perf_w5_", ".jar");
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
            System.err.println("Usage: PatchJetpackCurioCache <check|apply> <jarPath>");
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
            patched = patchCuriosCompat(raw, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [jetpack-curio]: " + ex.getMessage());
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
        description="v23 Wave 5 client FPS patcher: per-tick WeakReference cache on IronJetpacks CuriosCompat.findJetpackCurio."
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

    with tempfile.TemporaryDirectory(prefix="v23_perf_w5_") as td:
        src = Path(td) / "PatchJetpackCurioCache.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchJetpackCurioCache", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
