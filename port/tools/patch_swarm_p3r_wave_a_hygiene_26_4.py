#!/usr/bin/env python3
r"""Swarm Phase 3r Wave A log-hygiene ASM patcher (MC 26.4 / NeoForge 26.4.0.32-beta).

Deterministic, idempotent --apply / --check patcher targeting two runtime boot-warning
sources in `mods/`:

1. `nourished-0.2.7-beta.5.jar` -> `dev/maire/nourished/config/NourishedConfigLayoutMigration.class`
   - Problem: Existing servers and clients retain legacy `config/nourished/locks.json`
     alongside migrated `config/nourished/gameplay/locks.json` (identical JSON content,
     differing only in LF vs CRLF line endings). On every boot, `move(Path, Path)` logs:
       `[ConfigLayout] Both ...\locks.json and ...\gameplay\locks.json exist, leaving the old one alone`
   - Fix: Before logging the duplicate warning when both paths exist, call a synthetic
     helper `oalgo$deleteIdenticalLegacyFile(Path oldPath, Path newPath)`. If both are
     regular files whose UTF-8 text (with `\r\n` normalized to `\n` and trimmed) is equal,
     delete the obsolete `oldPath` silently and return without warning. If the files differ
     (user-customized config) or are directories, preserve the original WARN and leave both
     untouched.
   - Disjoint from `patch_swarm_p2y_nourished_modonomicon_26_4.py`,
     `patch_swarm_p3d_nourished_colors_26_4.py`, and `patch_swarm_p3p_gui_text_alpha_26_4.py`.

2. `flywheel-neoforge-1.0.7-mc26.4.jar` -> `dev/engine_room/flywheel/impl/NeoForgeFlwConfig$ClientConfig.class`
   - Problem: `<init>(ModConfigSpec$Builder)` defines `workerThreads` via
     `defineInRange("workerThreads", -1, -1, Runtime.getRuntime().availableProcessors())`.
     Because NeoForge `ModConfigSpec.isCorrect(...)` compares the generated
     `# Range: -1 ~ <N>` comment string verbatim, `config/flywheel-client.toml`
     (`# Range: -1 ~ 32`) triggers `Configuration file .../flywheel-client.toml is not correct. Correcting`
     on every machine whose logical CPU count != 32. Meanwhile `FlwTaskExecutor$AtomicLazy.initialize()`
     already clamps positive `workerThreads` to `Runtime.getRuntime().availableProcessors()` at runtime.
   - Fix: Replace `Runtime.getRuntime().availableProcessors()` with constant `32` (`BIPUSH 32`)
     in `NeoForgeFlwConfig$ClientConfig.<init>`, keeping the TOML schema/comment range
     `# Range: -1 ~ 32` identical on all CPUs while preserving runtime clamping.
   - Disjoint from `patch_swarm_p3a_flywheel_shutdown_26_4.py` (`ThreadGroupNotifier.class`).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `COMPUTE_FRAMES`, `CheckClassAdapter`),
preserves `ZIP_STORED` on directories / nested `*.jar` entries, verifies `testzip()`,
and performs atomic replacement with Windows retry.

Usage:
    python port/tools/patch_swarm_p3r_wave_a_hygiene_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3r_wave_a_hygiene_26_4.py --check <mods_dir> [--asm-dir <path>]
Exit codes: 0 ok / patched, 1 pending (--check) or failure, 2 usage / tooling error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

NOURISHED_JAR = "nourished-0.2.7-beta.5.jar"
FLYWHEEL_JAR = "flywheel-neoforge-1.0.7-mc26.4.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-wave-a-hygiene-26.4.marker"

_LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
_JAVA_HOME = Path(os.environ["JAVA_HOME"]) if os.environ.get("JAVA_HOME") else None
DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = tuple(
    p
    for p in (
        str(_JAVA_HOME / "bin" / "java.exe") if _JAVA_HOME else None,
        str(_LOCAL / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
    )
    if p
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = tuple(
    p
    for p in (
        str(_JAVA_HOME / "bin" / "javac.exe") if _JAVA_HOME else None,
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
    if p
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"),
    str(_LOCAL / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3rWaveAHygienePatcher {
    private static final String NOURISHED_JAR = "nourished-0.2.7-beta.5.jar";
    private static final String NOURISHED_CLASS = "dev/maire/nourished/config/NourishedConfigLayoutMigration.class";
    private static final String NOURISHED_OWNER = "dev/maire/nourished/config/NourishedConfigLayoutMigration";
    private static final String NOURISHED_HELPER = "oalgo$deleteIdenticalLegacyFile";
    private static final String NOURISHED_HELPER_DESC = "(Ljava/nio/file/Path;Ljava/nio/file/Path;)Z";

    private static final String FLYWHEEL_JAR = "flywheel-neoforge-1.0.7-mc26.4.jar";
    private static final String FLYWHEEL_CLASS = "dev/engine_room/flywheel/impl/NeoForgeFlwConfig$ClientConfig.class";
    private static final int FLYWHEEL_MAX_THREADS_SPEC = 32;

    private static final String MARKER_ENTRY = "META-INF/oalgo-p3r-wave-a-hygiene-26.4.marker";
    private static final byte[] MARKER_BYTES = "p3r-wave-a-hygiene-26.4\n".getBytes(StandardCharsets.UTF_8);
    private static final int IO_BUF = 65536;

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !(args[0].equals("apply") || args[0].equals("check"))) {
            System.err.println("Usage: SwarmP3rWaveAHygienePatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = args[0].equals("apply");
        Path modsDir = Paths.get(args[1]);
        boolean ok = true;
        ok &= processNourished(modsDir.resolve(NOURISHED_JAR), apply);
        ok &= processFlywheel(modsDir.resolve(FLYWHEEL_JAR), apply);
        System.exit(ok ? 0 : 1);
    }

    private static boolean processNourished(Path jar, boolean apply) throws Exception {
        if (!Files.isRegularFile(jar)) {
            System.out.println("FAIL: missing jar " + jar);
            return false;
        }
        byte[] orig;
        boolean hasMarker;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            ZipEntry e = zf.getEntry(NOURISHED_CLASS);
            if (e == null) {
                System.out.println("FAIL: missing " + NOURISHED_CLASS);
                return false;
            }
            orig = readAll(zf.getInputStream(e));
            hasMarker = zf.getEntry(MARKER_ENTRY) != null;
        }

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean hasHelper = false;
        MethodNode moveMethod = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(NOURISHED_HELPER) && mn.desc.equals(NOURISHED_HELPER_DESC)) {
                hasHelper = true;
            } else if (mn.name.equals("move") && mn.desc.equals("(Ljava/nio/file/Path;Ljava/nio/file/Path;)V")) {
                moveMethod = mn;
            }
        }
        if (moveMethod == null) {
            System.out.println("FAIL: move(Path, Path)V not found in " + NOURISHED_CLASS);
            return false;
        }
        boolean moveCallsHelper = false;
        for (AbstractInsnNode in : moveMethod.instructions) {
            if (in instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(NOURISHED_OWNER)
                    && mi.name.equals(NOURISHED_HELPER)
                    && mi.desc.equals(NOURISHED_HELPER_DESC)) {
                moveCallsHelper = true;
            }
        }

        if (hasHelper && moveCallsHelper && hasMarker) {
            System.out.println((apply ? "ALREADY_PATCHED: " : "OK: ") + NOURISHED_JAR);
            return true;
        }
        if (!apply) {
            System.out.println("PENDING: " + NOURISHED_JAR + " (NourishedConfigLayoutMigration duplicate-file cleanup)");
            return false;
        }

        if (!(hasHelper && moveCallsHelper)) {
            // Find the exact LOGGER.warn("[ConfigLayout] Both {} and {} exist, leaving the old one alone", ...)
            // anchor right after `getstatic dev/maire/nourished/core/Nourished.LOGGER`
            FieldInsnNode loggerAnchor = null;
            for (AbstractInsnNode in : moveMethod.instructions) {
                if (in instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("dev/maire/nourished/core/Nourished")
                        && fi.name.equals("LOGGER")) {
                    AbstractInsnNode next = nextReal(fi.getNext());
                    if (next instanceof LdcInsnNode ldc
                            && ldc.cst instanceof String s
                            && s.contains("leaving the old one alone")) {
                        loggerAnchor = fi;
                        break;
                    }
                }
            }
            if (loggerAnchor == null) {
                System.out.println("FAIL: could not locate duplicate-file LOGGER.warn anchor in move()");
                return false;
            }

            if (!moveCallsHelper) {
                InsnList guard = new InsnList();
                LabelNode keepWarn = new LabelNode();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, NOURISHED_OWNER, NOURISHED_HELPER, NOURISHED_HELPER_DESC, false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, keepWarn));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(keepWarn);
                moveMethod.instructions.insertBefore(loggerAnchor, guard);
            }

            if (!hasHelper) {
                cn.methods.add(buildDeleteIdenticalHelper());
            }
        }

        byte[] patched = emitAndVerify(cn);
        Map<String, byte[]> updates = new LinkedHashMap<>();
        updates.put(NOURISHED_CLASS, patched);
        updates.put(MARKER_ENTRY, MARKER_BYTES);
        rewriteJar(jar, updates);
        System.out.println("PATCHED: " + NOURISHED_JAR);
        return true;
    }

    private static MethodNode buildDeleteIdenticalHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                NOURISHED_HELPER,
                NOURISHED_HELPER_DESC,
                null,
                null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode returnFalse = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));

        InsnList ins = mn.instructions;
        ins.add(tryStart);
        // LinkOption[] noOpts = new LinkOption[0];
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (!Files.isRegularFile(oldPath, noOpts)) return false;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "isRegularFile",
                "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z",
                false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, returnFalse));

        // if (!Files.isRegularFile(newPath, noOpts)) return false;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "isRegularFile",
                "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z",
                false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, returnFalse));

        // String oldText = Files.readString(oldPath, StandardCharsets.UTF_8).replace("\r\n", "\n").trim();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "java/nio/charset/StandardCharsets", "UTF_8", "Ljava/nio/charset/Charset;"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "readString",
                "(Ljava/nio/file/Path;Ljava/nio/charset/Charset;)Ljava/lang/String;",
                false));
        ins.add(new LdcInsnNode("\r\n"));
        ins.add(new LdcInsnNode("\n"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "java/lang/String",
                "replace",
                "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;",
                false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // String newText = Files.readString(newPath, StandardCharsets.UTF_8).replace("\r\n", "\n").trim();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "java/nio/charset/StandardCharsets", "UTF_8", "Ljava/nio/charset/Charset;"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "readString",
                "(Ljava/nio/file/Path;Ljava/nio/charset/Charset;)Ljava/lang/String;",
                false));
        ins.add(new LdcInsnNode("\r\n"));
        ins.add(new LdcInsnNode("\n"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "java/lang/String",
                "replace",
                "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;",
                false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (oldText.equals(newText)) { Files.deleteIfExists(oldPath); return true; }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, returnFalse));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/nio/file/Files", "deleteIfExists", "(Ljava/nio/file/Path;)Z", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(tryEnd);
        ins.add(returnFalse);
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(catchHandler);
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static boolean processFlywheel(Path jar, boolean apply) throws Exception {
        if (!Files.isRegularFile(jar)) {
            System.out.println("FAIL: missing jar " + jar);
            return false;
        }
        byte[] orig;
        boolean hasMarker;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            ZipEntry e = zf.getEntry(FLYWHEEL_CLASS);
            if (e == null) {
                System.out.println("FAIL: missing " + FLYWHEEL_CLASS);
                return false;
            }
            orig = readAll(zf.getInputStream(e));
            hasMarker = zf.getEntry(MARKER_ENTRY) != null;
        }

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode init = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("<init>")
                    && mn.desc.equals("(Lnet/neoforged/neoforge/common/ModConfigSpec$Builder;)V")) {
                init = mn;
                break;
            }
        }
        if (init == null) {
            System.out.println("FAIL: ClientConfig.<init>(Builder) not found in " + FLYWHEEL_CLASS);
            return false;
        }

        MethodInsnNode getRuntime = null;
        MethodInsnNode availProcs = null;
        boolean hasFixedBound = false;
        for (AbstractInsnNode in : init.instructions) {
            if (in instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Runtime")
                    && mi.name.equals("getRuntime")
                    && mi.desc.equals("()Ljava/lang/Runtime;")) {
                AbstractInsnNode next = nextReal(mi.getNext());
                if (next instanceof MethodInsnNode mi2
                        && mi2.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi2.owner.equals("java/lang/Runtime")
                        && mi2.name.equals("availableProcessors")
                        && mi2.desc.equals("()I")) {
                    getRuntime = mi;
                    availProcs = mi2;
                    break;
                }
            }
            if (in instanceof IntInsnNode ii
                    && ii.getOpcode() == Opcodes.BIPUSH
                    && ii.operand == FLYWHEEL_MAX_THREADS_SPEC) {
                AbstractInsnNode next = nextReal(ii.getNext());
                if (next instanceof MethodInsnNode mi
                        && mi.name.equals("defineInRange")
                        && mi.desc.startsWith("(Ljava/lang/String;III)")) {
                    hasFixedBound = true;
                }
            }
        }

        if (getRuntime == null && hasFixedBound && hasMarker) {
            System.out.println((apply ? "ALREADY_PATCHED: " : "OK: ") + FLYWHEEL_JAR);
            return true;
        }
        if (getRuntime == null && !hasFixedBound) {
            System.out.println("FAIL: Runtime.availableProcessors() pattern not found in " + FLYWHEEL_CLASS);
            return false;
        }
        if (!apply) {
            System.out.println("PENDING: " + FLYWHEEL_JAR + " (workerThreads fixed upper bound " + FLYWHEEL_MAX_THREADS_SPEC + ")");
            return false;
        }

        if (getRuntime != null) {
            init.instructions.insertBefore(getRuntime, new IntInsnNode(Opcodes.BIPUSH, FLYWHEEL_MAX_THREADS_SPEC));
            init.instructions.remove(getRuntime);
            init.instructions.remove(availProcs);
        }

        byte[] patched = emitAndVerify(cn);
        Map<String, byte[]> updates = new LinkedHashMap<>();
        updates.put(FLYWHEEL_CLASS, patched);
        updates.put(MARKER_ENTRY, MARKER_BYTES);
        rewriteJar(jar, updates);
        System.out.println("PATCHED: " + FLYWHEEL_JAR);
        return true;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static byte[] emitAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                try {
                    return super.getCommonSuperClass(type1, type2);
                } catch (Throwable ignored) {
                    return "java/lang/Object";
                }
            }
        };
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // Structural + frame verification via CheckClassAdapter
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        return bytes;
    }

    private static void rewriteJar(Path jar, Map<String, byte[]> updates) throws IOException {
        Path tmp = jar.resolveSibling(jar.getFileName().toString() + ".tmp." + ProcessHandle.current().pid());
        Set<String> written = new HashSet<>();
        try {
            try (ZipFile zf = new ZipFile(jar.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    String upper = name.toUpperCase(Locale.ROOT);
                    if (upper.startsWith("META-INF/")
                            && (upper.endsWith(".SF")
                                    || upper.endsWith(".RSA")
                                    || upper.endsWith(".DSA")
                                    || upper.endsWith(".EC"))) {
                        continue;
                    }
                    if (!written.add(name)) {
                        continue;
                    }
                    byte[] replacement = updates.get(name);
                    if (replacement != null) {
                        writeEntry(zos, name, replacement, in.getMethod(), in.getTime());
                    } else if (in.isDirectory()) {
                        ZipEntry dir = new ZipEntry(name);
                        dir.setMethod(ZipEntry.STORED);
                        dir.setSize(0);
                        dir.setCompressedSize(0);
                        dir.setCrc(0);
                        if (in.getTime() > 0) dir.setTime(in.getTime());
                        zos.putNextEntry(dir);
                        zos.closeEntry();
                    } else {
                        byte[] raw = readAll(zf.getInputStream(in));
                        int method = name.toLowerCase(Locale.ROOT).endsWith(".jar") ? ZipEntry.STORED : in.getMethod();
                        writeEntry(zos, name, raw, method, in.getTime());
                    }
                }
                for (Map.Entry<String, byte[]> kv : updates.entrySet()) {
                    if (written.add(kv.getKey())) {
                        writeEntry(zos, kv.getKey(), kv.getValue(), ZipEntry.DEFLATED, -1L);
                    }
                }
            }
            // Verify ZIP integrity before replacing target
            try (ZipFile check = new ZipFile(tmp.toFile())) {
                Enumeration<? extends ZipEntry> en = check.entries();
                byte[] buf = new byte[IO_BUF];
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    try (InputStream is = check.getInputStream(ze)) {
                        while (is.read(buf) != -1) {
                            // stream CRC check
                        }
                    }
                }
            }
            IOException last = null;
            for (int i = 0; i < 10; i++) {
                try {
                    Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                    last = null;
                    break;
                } catch (AtomicMoveNotSupportedException ex) {
                    Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
                    last = null;
                    break;
                } catch (IOException ex) {
                    last = ex;
                    try { Thread.sleep(150); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); }
                }
            }
            if (last != null) throw last;
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int method, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time > 0) {
            out.setTime(time);
        } else {
            out.setTimeLocal(LocalDateTime.of(2026, 1, 1, 0, 0, 0));
        }
        if (method == ZipEntry.STORED || name.toLowerCase(Locale.ROOT).endsWith(".jar")) {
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
        zos.write(data);
        zos.closeEntry();
    }

    private static byte[] readAll(InputStream is) throws IOException {
        try (InputStream in = is; ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[IO_BUF];
            int n;
            while ((n = in.read(buf)) != -1) {
                baos.write(buf, 0, n);
            }
            return baos.toByteArray();
        }
    }
}
"""


def find_exe(candidates: tuple[str, ...], fallback_name: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    found = shutil.which(fallback_name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {fallback_name}")


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    roots = [Path(explicit_dir)] if explicit_dir else [Path(r) for r in DEFAULT_ASM_ROOTS]
    needed = ("asm", "asm-tree", "asm-util", "asm-analysis")
    best: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*.jar"):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for art in needed:
                if name.startswith(f"{art}-9.") and name.endswith(".jar"):
                    prev = best.get(art)
                    if prev is None or name > prev.name:
                        best[art] = p
    missing = [a for a in needed if a not in best]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x jars {missing} under {[str(r) for r in roots]}")
    return [str(best[a]) for a in needed]


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry in {jar_path}: {bad}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Swarm p3r Wave A log-hygiene ASM patcher (MC 26.4)")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--apply", action="store_true", help="Apply Wave A patches idempotently")
    grp.add_argument("--check", action="store_true", help="Check whether Wave A patches are applied")
    ap.add_argument("mods_dir", type=Path, help="Directory containing target mod JARs")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    if not args.mods_dir.is_dir():
        print(f"ERROR: mods_dir not found: {args.mods_dir}", file=sys.stderr)
        return 2

    try:
        java_exe = find_exe(DEFAULT_JAVA_CANDIDATES, "java")
        javac_exe = find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
        asm_jars = find_asm_jars(args.asm_dir)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="p3r_wave_a_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP3rWaveAHygienePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        cproc = subprocess.run([javac_exe, "-cp", cp, str(src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            print("ERROR: javac failed:\n" + cproc.stderr, file=sys.stderr)
            return 2
        mode = "apply" if args.apply else "check"
        rproc = subprocess.run(
            [java_exe, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmP3rWaveAHygienePatcher", mode, str(args.mods_dir)],
            capture_output=True,
            text=True,
        )
        if rproc.stdout:
            print(rproc.stdout.rstrip())
        if rproc.stderr:
            print(rproc.stderr.rstrip(), file=sys.stderr)
        if rproc.returncode == 0 and args.apply:
            for jname in (NOURISHED_JAR, FLYWHEEL_JAR):
                verify_zip_integrity(args.mods_dir / jname)
        return rproc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
