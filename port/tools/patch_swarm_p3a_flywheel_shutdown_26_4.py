#!/usr/bin/env python3
"""Swarm Phase 3a Flywheel client-shutdown hang ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher for `flywheel-neoforge-1.0.7-mc26.4.jar`.

Problem: every client close (WM_CLOSE / quit) hit the 22-28 s `Client shutdown watchdog`
FATAL and wrote a crash report. Thread dump: the render thread sits in
`ParallelTaskExecutor.stopWorkers()` -> `Thread.join()` on `Flywheel Task Executor #N`,
which is WAITING in `ThreadGroupNotifier.awaitNotification()` -> `Object.wait()` (no timeout).

Cause: a lost-wakeup race. `WorkerThread.run()` is
    while (running.get()) { task = taskQueue.pollFirst(); if (task != null) process; else spinThenWait(); }
and `spinThenWait()` ends in `awaitNotification()` = plain `wait()`. `stopWorkers()` does
`running.getAndSet(false)`, `synchronized (notifier) { notifyAll(); }`, then `join()`. If a worker
already passed the `running.get()` check but has not entered `wait()` yet when `notifyAll()` fires,
the notification is lost and the worker sleeps forever, so `join()` never returns.

Fix (1 instruction pair): in `dev/engine_room/flywheel/impl/task/ThreadGroupNotifier.awaitNotification()`
replace `Object.wait()V` with `Object.wait(50L)V`. The sleep is bounded, the worker re-checks
`running` at most 50 ms later and exits. Normal wakeups via `postNotification()` are unchanged;
idle workers wake 20x/s, which is negligible.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, `CheckClassAdapter`),
preserves STORED entries + CRC32, verifies 0 duplicate entries + full stream/CRC before an atomic
replace with retry, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p3a_flywheel_shutdown_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3a_flywheel_shutdown_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TARGET_JAR = "flywheel-neoforge-1.0.7-mc26.4.jar"
TARGET_CLASS = "dev/engine_room/flywheel/impl/task/ThreadGroupNotifier.class"

_LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(_LOCAL / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(_LOCAL / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3aFlywheelShutdownPatcher {
    private static final String TARGET_JAR = "flywheel-neoforge-1.0.7-mc26.4.jar";
    private static final String TARGET_CLASS = "dev/engine_room/flywheel/impl/task/ThreadGroupNotifier.class";
    private static final int IO_BUF = 65536;

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !(args[0].equals("apply") || args[0].equals("check"))) {
            System.err.println("Usage: SwarmP3aFlywheelShutdownPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = args[0].equals("apply");
        Path jar = Paths.get(args[1]).resolve(TARGET_JAR);
        if (!Files.isRegularFile(jar)) {
            System.out.println("FAIL: missing jar " + jar);
            System.exit(1);
        }
        byte[] orig;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            ZipEntry e = zf.getEntry(TARGET_CLASS);
            if (e == null) {
                System.out.println("FAIL: missing " + TARGET_CLASS);
                System.exit(1);
            }
            orig = readAll(zf.getInputStream(e));
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("awaitNotification") && m.desc.equals("()V")) mn = m;
        }
        if (mn == null) {
            System.out.println("FAIL: awaitNotification()V not found");
            System.exit(1);
        }
        MethodInsnNode plain = null;
        boolean bounded = false;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Object") && mi.name.equals("wait")) {
                if (mi.desc.equals("()V")) plain = mi;
                else if (mi.desc.equals("(J)V")) bounded = true;
            }
        }
        if (plain == null) {
            if (bounded) {
                System.out.println((apply ? "ALREADY_PATCHED: " : "OK: ") + TARGET_JAR + " (wait(50L) present)");
                System.exit(0);
            }
            System.out.println("FAIL: no Object.wait call found in awaitNotification");
            System.exit(1);
        }
        if (!apply) {
            System.out.println("PENDING: " + TARGET_JAR + " (unbounded Object.wait())");
            System.exit(1);
        }
        // stack before: [this]  ->  [this, 50L]  ->  wait(J)V
        mn.instructions.insertBefore(plain, new LdcInsnNode(Long.valueOf(50L)));
        plain.desc = "(J)V";

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] patched = cw.toByteArray();

        long before = Files.size(jar);
        rewrite(jar, patched);
        System.out.println("PATCHED: " + TARGET_JAR + " (" + before + " -> " + Files.size(jar)
            + " B, " + TARGET_CLASS + " wait() -> wait(50L))");
    }

    private static void rewrite(Path jar, byte[] patched) throws Exception {
        Path tmp = jar.resolveSibling(jar.getFileName() + ".swarmp3a.tmp");
        try {
            try (ZipFile zf = new ZipFile(jar.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                zos.setLevel(6);
                Set<String> seen = new HashSet<>();
                boolean replaced = false;
                byte[] buf = new byte[IO_BUF];
                for (Enumeration<? extends ZipEntry> en = zf.entries(); en.hasMoreElements();) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (!seen.add(name)) throw new IOException("Duplicate ZIP entry: " + name);
                    boolean isTarget = name.equals(TARGET_CLASS);
                    byte[] data = null;
                    boolean stored = in.getMethod() == ZipEntry.STORED || name.endsWith("/");
                    if (isTarget) { data = patched; replaced = true; }
                    else if (stored) data = name.endsWith("/") ? new byte[0] : readAll(zf.getInputStream(in));
                    ZipEntry out = new ZipEntry(name);
                    if (in.getTime() >= 0) out.setTime(in.getTime());
                    if (stored || (isTarget && in.getMethod() == ZipEntry.STORED)) {
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                        zos.putNextEntry(out);
                        if (data.length > 0) zos.write(data);
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                        zos.putNextEntry(out);
                        if (data != null) zos.write(data);
                        else try (InputStream is = zf.getInputStream(in)) {
                            int n;
                            while ((n = is.read(buf)) >= 0) zos.write(buf, 0, n);
                        }
                    }
                    zos.closeEntry();
                }
                if (!replaced) throw new IOException("target entry not written");
            }
            Set<String> seen = new HashSet<>();
            byte[] buf = new byte[IO_BUF];
            try (ZipFile zf = new ZipFile(tmp.toFile())) {
                for (Enumeration<? extends ZipEntry> en = zf.entries(); en.hasMoreElements();) {
                    ZipEntry ze = en.nextElement();
                    if (!seen.add(ze.getName())) throw new IOException("Duplicate after rewrite: " + ze.getName());
                    try (InputStream is = zf.getInputStream(ze)) { while (is.read(buf) >= 0) { } }
                }
            }
            IOException last = null;
            for (int i = 0; i < 8; i++) {
                try {
                    try { Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE); }
                    catch (AtomicMoveNotSupportedException e) { Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING); }
                    return;
                } catch (IOException e) { last = e; Thread.sleep(500L); }
            }
            throw last;
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[IO_BUF];
        int n;
        while ((n = is.read(buf)) >= 0) bos.write(buf, 0, n);
        return bos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}. Checked: {candidates}")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots = ([Path(asm_dir)] if asm_dir else []) + [Path(c) for c in DEFAULT_ASM_ROOTS]
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        jars: dict[str, str] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            for req in required:
                if jar.name.startswith(req) and req not in jars:
                    jars[req] = str(jar)
        if len(jars) == len(required):
            return [jars[r] for r in required]
    raise FileNotFoundError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis). Pass --asm-dir.")


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"Duplicate ZIP entries in {jar_path.name}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry {bad} in {jar_path.name}")


def run_patcher(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    cp = os.pathsep.join(find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="swarm_p3a_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP3aFlywheelShutdownPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + (comp.stdout + comp.stderr).decode("utf-8", errors="replace"), file=sys.stderr)
            return 2
        proc = subprocess.run(
            [java, "-cp", cp + os.pathsep + str(td_path), "SwarmP3aFlywheelShutdownPatcher", mode, str(mods_dir)],
            capture_output=True,
        )
        out = (proc.stdout + proc.stderr).decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if mode == "apply" and proc.returncode == 0:
            verify_zip_integrity(mods_dir / TARGET_JAR)
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Bound Flywheel's worker wait() so client shutdown cannot hang (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Patch in place inside MODS_DIR.")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether the patch is applied.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()
    mode = "apply" if args.apply else "check"
    mods_dir = Path(args.apply or args.check)
    if not mods_dir.is_dir():
        print(f"FAIL: mods directory does not exist: {mods_dir}", file=sys.stderr)
        return 2
    t0 = time.monotonic()
    rc = run_patcher(mode, mods_dir, args.asm_dir)
    dt = time.monotonic() - t0
    if rc == 0:
        print(f"p3a {mode}: OK ({dt:.2f}s)")
    elif mode == "check" and rc == 1:
        print(f"p3a {mode}: PENDING ({dt:.2f}s)")
    else:
        print(f"p3a {mode}: FAILED rc={rc} ({dt:.2f}s)", file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
