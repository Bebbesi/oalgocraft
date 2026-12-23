#!/usr/bin/env python3
"""
v23 World Creation / Server Boot Speed Optimization patcher for DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar (MC 26.4).

Eliminates the ~4.72s synchronous `Server thread` stall during `Preparing level "world"` in
`mobius.seedrenderer.dh.SeedWorldGenBinding.onLevelLoad(DhApiEventParam)`:

- Root cause: `SeedWorldGenBinding.onLevelLoad` runs synchronously on `Server thread` inside
  `MinecraftServer.createLevels` (`DhApiLevelLoadEvent`), spending ~4,719 ms compiling biome
  trees, sampling climate R-tree / terrain overrides, and checking folded space before calling
  `DhApi.worldGenOverrides.registerWorldGeneratorOverride(...)` (which is backed by a
  `ConcurrentHashMap`).
- Fix:
  1. Renames `SeedWorldGenBinding.onLevelLoad(DhApiEventParam)` to package-private
     `oalgo$onLevelLoadSync(DhApiEventParam)`.
  2. Replaces `onLevelLoad(DhApiEventParam)` with a non-blocking dispatcher that fast-filters
     non-`ServerLevel` events synchronously and runs `oalgo$onLevelLoadSync(param)` on a
     low-priority (priority 3, matching DH so it never starves spawn chunk generation) daemon
     thread `SeedRenderer-LevelBind` via `mobius.seedrenderer.dh.OalgoSeedLevelBindTask`.

Preserves prior `#419` and `#444` (`OalgoSeedSharingAsync`) patches in `DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar`.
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

TARGET_JAR = "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar"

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

public final class PatchSeedGenAsyncLevelBind {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS = "mobius/seedrenderer/dh/SeedWorldGenBinding.class";
    private static final String OWNER = "mobius/seedrenderer/dh/SeedWorldGenBinding";
    private static final String TASK_CLASS = "mobius/seedrenderer/dh/OalgoSeedLevelBindTask.class";
    private static final String TASK_OWNER = "mobius/seedrenderer/dh/OalgoSeedLevelBindTask";

    private static final String PARAM_TYPE =
            "com/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiEventParam";
    private static final String EVENT_PARAM_TYPE =
            "com/seibel/distanthorizons/api/methods/events/abstractEvents/DhApiLevelLoadEvent$EventParam";
    private static final String LEVEL_WRAPPER_TYPE =
            "com/seibel/distanthorizons/api/interfaces/world/IDhApiLevelWrapper";
    private static final String METHOD_DESC = "(L" + PARAM_TYPE + ";)V";
    private static final String SYNC_NAME = "oalgo$onLevelLoadSync";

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

    private static byte[] buildTaskClass(int version) throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = version;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = TASK_OWNER;
        cn.superName = "java/lang/Object";
        cn.interfaces = Collections.singletonList("java/lang/Runnable");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "binding", "L" + OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "param", "L" + PARAM_TYPE + ";", null, null));

        // Constructor: (SeedWorldGenBinding, DhApiEventParam) -> void
        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>",
                "(L" + OWNER + ";L" + PARAM_TYPE + ";)V", null, null);
        InsnList ii = init.instructions;
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, TASK_OWNER, "binding", "L" + OWNER + ";"));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ii.add(new FieldInsnNode(Opcodes.PUTFIELD, TASK_OWNER, "param", "L" + PARAM_TYPE + ";"));
        ii.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // run(): this.binding.oalgo$onLevelLoadSync(this.param);
        MethodNode run = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
        InsnList ri = run.instructions;
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TASK_OWNER, "binding", "L" + OWNER + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TASK_OWNER, "param", "L" + PARAM_TYPE + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, SYNC_NAME, METHOD_DESC, false));
        ri.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(run);

        return writeAndVerify(cn);
    }

    private static MethodNode buildAsyncOnLevelLoad(String signature) {
        // public void onLevelLoad(DhApiEventParam param)
        // Locals:
        //   0: this (SeedWorldGenBinding)
        //   1: DhApiEventParam param
        //   2: Object epObj / EventParam
        //   3: Thread t
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "onLevelLoad", METHOD_DESC, signature, null);
        InsnList il = m.instructions;

        LabelNode lRet = new LabelNode();

        // if (param == null || param.value == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, PARAM_TYPE, "value", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, EVENT_PARAM_TYPE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // Object wrapped = ((EventParam) epObj).levelWrapper.getWrappedMcObject();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, EVENT_PARAM_TYPE));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EVENT_PARAM_TYPE, "levelWrapper",
                "L" + LEVEL_WRAPPER_TYPE + ";"));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode lWrapOk = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lWrapOk));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lWrapOk);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{OWNER, PARAM_TYPE, "java/lang/Object"},
                1, new Object[]{LEVEL_WRAPPER_TYPE}));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_WRAPPER_TYPE,
                "getWrappedMcObject", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // Thread t = new Thread(new OalgoSeedLevelBindTask(this, param), "SeedRenderer-LevelBind");
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Thread"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, TASK_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TASK_OWNER, "<init>",
                "(L" + OWNER + ";L" + PARAM_TYPE + ";)V", false));
        il.add(new LdcInsnNode("SeedRenderer-LevelBind"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Thread", "<init>",
                "(Ljava/lang/Runnable;Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // t.setDaemon(true); t.setPriority(3); t.start();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setPriority", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "start", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{OWNER, PARAM_TYPE},
                0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        return m;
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
        for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
            if (!entries.containsKey(e.getKey())) {
                entries.put(e.getKey(), e.getValue());
                storedFlags.put(e.getKey(), false);
            }
        }

        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_seed_bind_", ".jar");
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
            System.err.println("Usage: PatchSeedGenAsyncLevelBind <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] raw;
        boolean hasTask;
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
            hasTask = zf.getEntry(TASK_CLASS) != null;
        }

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode orig = findMethod(cn, "onLevelLoad", METHOD_DESC);
        MethodNode sync = findMethod(cn, SYNC_NAME, METHOD_DESC);

        if (orig != null && sync != null && hasTask) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }
        if (orig == null) {
            System.err.println("ERROR [seedgen-async-levelbind]: Missing SeedWorldGenBinding.onLevelLoad");
            System.exit(2);
            return;
        }
        if (checkOnly) {
            System.err.println("ERROR [seedgen-async-levelbind]: UNPATCHED: SeedWorldGenBinding.onLevelLoad is synchronous");
            System.exit(1);
            return;
        }

        String sig = orig.signature;
        orig.name = SYNC_NAME;
        orig.access = orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE);
        cn.methods.add(buildAsyncOnLevelLoad(sig));

        byte[] patchedBinding = writeAndVerify(cn);
        byte[] taskBytes = buildTaskClass(cn.version);

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(TARGET_CLASS, patchedBinding);
        replacements.put(TASK_CLASS, taskBytes);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + TARGET_CLASS + " + " + TASK_CLASS + ")");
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
        description="v23 worldgen speed patcher: move SeedWorldGenBinding.onLevelLoad off Server thread."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or DistantHorizonsSeedGen JAR to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or DistantHorizonsSeedGen JAR to verify.")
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

    with tempfile.TemporaryDirectory(prefix="v23_seed_bind_") as td:
        src = Path(td) / "PatchSeedGenAsyncLevelBind.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run(
            [java, "-cp", td + os.pathsep + cp, "PatchSeedGenAsyncLevelBind", mode, str(jar_path)],
            capture_output=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
