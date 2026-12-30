#!/usr/bin/env python3
"""Guard Iron's Lib PatreonHandler async broadcast and reschedule after server stop.

Root cause (v1.0.72 baseline `IronsSpellbooks-Suite-26.4.jar`,
`io/redspace/ironslib/patreon/PatreonHandler.class`):
  - `doDataFetch()` runs an async `HttpClient.sendAsync(...)` whose completion callback
    executes on `ForkJoinPool.commonPool-worker-*`.
  - When a single-player integrated server stops/disconnects before the HTTP request
    completes, `shutdown()` cancels `scheduledTask` and shuts down `scheduler`, but never
    cancels the in-flight `CompletableFuture`.
  - `lambda$doDataFetch$1` -> `attemptLoadCache()` -> `applyCacheResult()` ->
    `broadcastSync()` -> `server.execute(lambda$broadcastSync$0)` then invokes
    `PlatformPacketDistributor.sendToAllPlayers(...)` -> `PacketDistributor.sendToAllPlayers(...)`
    -> `Objects.requireNonNull(ServerLifecycleHooks.getCurrentServer(), "Cannot send clientbound payloads on the client")`,
    logging `ERROR: Error executing task on Server` (`NullPointerException`).
  - `lambda$doDataFetch$2` also calls `scheduleNext(300L)` after `scheduler.shutdownNow()`.

Fix (zero exception swallowing, zero behavior change while server is running):
  - Adds `private static synthetic boolean oalgo$canBroadcastPatreon(MinecraftServer expected)`:
    returns `true` iff `ServerLifecycleHooks.getCurrentServer()` is non-null, matches `expected`
    (when non-null), `isRunning()`, `!isStopped()`, and `getPlayerList() != null`.
  - Guards `broadcastSync()V` HEAD with `oalgo$canBroadcastPatreon(this.server)`.
  - Guards `lambda$broadcastSync$0()V` HEAD with `oalgo$canBroadcastPatreon(null)` (TOCTOU safe).
  - Guards `scheduleNext(J)V` HEAD when `this.scheduler == null || this.scheduler.isShutdown()`.

Usage:
  py -3.14 port/tools/patch_s70_irons_patreon_guard_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  py -3.14 port/tools/patch_s70_irons_patreon_guard_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

TARGET_JAR = "IronsSpellbooks-Suite-26.4.jar"
TARGET_CLASS = "io/redspace/ironslib/patreon/PatreonHandler.class"

ASM_JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatreonGuardTransformer {
    private static final String OWNER = "io/redspace/ironslib/patreon/PatreonHandler";
    private static final String HELPER_NAME = "oalgo$canBroadcastPatreon";
    private static final String HELPER_DESC = "(Lnet/minecraft/server/MinecraftServer;)Z";
    private static final String SERVER_DESC = "Lnet/minecraft/server/MinecraftServer;";
    private static final String SERVER_INTERNAL = "net/minecraft/server/MinecraftServer";
    private static final String HOOKS_INTERNAL = "net/neoforged/neoforge/server/ServerLifecycleHooks";
    private static final String SCHED_DESC = "Ljava/util/concurrent/ScheduledExecutorService;";
    private static final String SCHED_INTERNAL = "java/util/concurrent/ScheduledExecutorService";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = args.length >= 3 ? Path.of(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        boolean hasHelper = false;
        boolean hasBroadcastGuard = false;
        boolean hasLambdaGuard = false;
        boolean hasScheduleGuard = false;

        MethodNode broadcastM = null;
        MethodNode lambdaM = null;
        MethodNode scheduleM = null;

        for (MethodNode m : cn.methods) {
            if (HELPER_NAME.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
            } else if ("broadcastSync".equals(m.name) && "()V".equals(m.desc)) {
                broadcastM = m;
                hasBroadcastGuard = callsHelper(m);
            } else if ("lambda$broadcastSync$0".equals(m.name) && "()V".equals(m.desc)) {
                lambdaM = m;
                hasLambdaGuard = callsHelper(m);
            } else if ("scheduleNext".equals(m.name) && "(J)V".equals(m.desc)) {
                scheduleM = m;
                hasScheduleGuard = callsIsShutdown(m);
            }
        }

        if (broadcastM == null || lambdaM == null || scheduleM == null) {
            throw new IllegalStateException(
                "Missing expected PatreonHandler methods: broadcastSync=" + (broadcastM != null)
                + " lambda$broadcastSync$0=" + (lambdaM != null)
                + " scheduleNext=" + (scheduleM != null)
            );
        }

        boolean already = hasHelper && hasBroadcastGuard && hasLambdaGuard && hasScheduleGuard;
        if ("check".equals(mode)) {
            System.out.println(already ? "ALREADY_PATCHED" : "NEEDS_PATCH");
            return;
        }
        if (already) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        // Duplicate (name, desc) protection before emitting helper.
        if (!hasHelper) {
            cn.methods.add(buildHelperMethod());
        }
        if (!hasBroadcastGuard) {
            injectBroadcastSyncGuard(broadcastM);
        }
        if (!hasLambdaGuard) {
            injectLambdaBroadcastGuard(lambdaM);
        }
        if (!hasScheduleGuard) {
            injectScheduleNextGuard(scheduleM);
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES.
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        // Structural verification (CheckClassAdapter syntax check + BasicVerifier + duplicate (name, desc) check).
        // Note: CheckClassAdapter.verify() uses SimpleVerifier which calls Class.forName on off-classpath MC/mod classes.
        verifyNoDuplicateMembers(outBytes);
        new ClassReader(outBytes).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        // BasicVerifier per transformed method (no off-classpath Class.forName).
        ClassNode outNode = new ClassNode(Opcodes.ASM9);
        new ClassReader(outBytes).accept(outNode, 0);
        for (MethodNode m : outNode.methods) {
            if (HELPER_NAME.equals(m.name)
                || "broadcastSync".equals(m.name)
                || "lambda$broadcastSync$0".equals(m.name)
                || "scheduleNext".equals(m.name)) {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(outNode.name, m);
            }
        }

        Files.write(outPath, outBytes);
        System.out.println("PATCHED");
    }

    private static boolean callsHelper(MethodNode m) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && OWNER.equals(mi.owner)
                && HELPER_NAME.equals(mi.name)
                && HELPER_DESC.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean callsIsShutdown(MethodNode m) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && SCHED_INTERNAL.equals(mi.owner)
                && "isShutdown".equals(mi.name)
                && "()Z".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildHelperMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lCheckState = new LabelNode();

        // MinecraftServer current = ServerLifecycleHooks.getCurrentServer();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOOKS_INTERNAL, "getCurrentServer", "()" + SERVER_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // if (current == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        // if (expected != null && current != expected) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckState));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
        // lCheckState: locals=[expected:MinecraftServer, current:MinecraftServer]
        il.add(lCheckState);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { SERVER_INTERNAL }, 0, null));
        // if (!current.isRunning()) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_INTERNAL, "isRunning", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        // if (current.isStopped()) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_INTERNAL, "isStopped", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        // if (current.getPlayerList() == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            SERVER_INTERNAL,
            "getPlayerList",
            "()Lnet/minecraft/server/players/PlayerList;",
            false
        ));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        // return true;
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        // lFalse: locals=[expected, current]
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        m.maxStack = 2;
        m.maxLocals = 2;
        return m;
    }

    private static void injectBroadcastSyncGuard(MethodNode m) {
        InsnList prefix = new InsnList();
        LabelNode lOk = new LabelNode();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "server", SERVER_DESC));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lOk);
        // Initial frame of broadcastSync() is [this]; unchanged at lOk.
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insert(prefix);
    }

    private static void injectLambdaBroadcastGuard(MethodNode m) {
        InsnList prefix = new InsnList();
        LabelNode lOk = new LabelNode();
        prefix.add(new InsnNode(Opcodes.ACONST_NULL));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lOk);
        // Initial frame of static lambda$broadcastSync$0() is []; unchanged at lOk.
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insert(prefix);
    }

    private static void injectScheduleNextGuard(MethodNode m) {
        InsnList prefix = new InsnList();
        LabelNode lSkip = new LabelNode();
        LabelNode lOk = new LabelNode();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "scheduler", SCHED_DESC));
        prefix.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "scheduler", SCHED_DESC));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SCHED_INTERNAL, "isShutdown", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lOk));
        prefix.add(lSkip);
        // Initial frame of scheduleNext(long) is [this, long]; unchanged at lSkip and lOk.
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lOk);
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insert(prefix);
    }

    private static void verifyNoDuplicateMembers(byte[] classBytes) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(classBytes).accept(cn, ClassReader.SKIP_CODE);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field: " + f.name + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method: " + m.name + m.desc);
            }
        }
    }
}
"""


def _run_transformer(raw_class: bytes, mode: str, asm_dir: str | None) -> tuple[bool, bytes | None]:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="s70_irons_patreon_") as td:
        tdir = Path(td)
        src = tdir / "PatreonGuardTransformer.java"
        in_cls = tdir / "PatreonHandler.class"
        out_cls = tdir / "PatreonHandler.out.class"
        src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
        in_cls.write_bytes(raw_class)

        subprocess.run([javac_exe, "-cp", asm_cp, "-d", str(tdir), str(src)], check=True)
        cp = f"{tdir}{os.pathsep}{asm_cp}"
        cmd = [java_exe, "-Xverify:all", "-cp", cp, "PatreonGuardTransformer", mode, str(in_cls)]
        if mode == "apply":
            cmd.append(str(out_cls))
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ASM transformer failed (rc={proc.returncode}): {proc.stdout}\n{proc.stderr}")
        verdict = proc.stdout.strip().splitlines()[-1].strip() if proc.stdout.strip() else ""
        if verdict == "ALREADY_PATCHED":
            return False, None
        if verdict == "NEEDS_PATCH":
            return True, None
        if verdict == "PATCHED":
            return True, out_cls.read_bytes()
        raise RuntimeError(f"Unexpected ASM transformer verdict: {verdict!r} (stdout={proc.stdout!r})")


def _resolve_target_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Guard Iron's Lib PatreonHandler post-stop broadcast/reschedule.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_MODS_DIR", help="Read-only check (exit 0=patched, 1=pending)")
    mode.add_argument("--apply", metavar="JAR_OR_MODS_DIR", help="Apply patch idempotently in place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    jar_path = _resolve_target_jar(Path(args.check or args.apply))
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"ERROR: {TARGET_CLASS} not found in {jar_path}", file=sys.stderr)
                return 2
            raw_class = zf.read(TARGET_CLASS)

        if args.check:
            needs_patch, _ = _run_transformer(raw_class, "check", args.asm_dir)
            print(f"CHECK {jar_path.name}: {'NEEDS_PATCH' if needs_patch else 'ALREADY_PATCHED'}")
            return 1 if needs_patch else 0

        needs_patch, patched_bytes = _run_transformer(raw_class, "apply", args.asm_dir)
        if not needs_patch or patched_bytes is None:
            print(f"APPLY {jar_path.name}: ALREADY_PATCHED")
            return 0

        rewrite_jar_atomic(jar_path, {TARGET_CLASS: patched_bytes})
        verify_zip_integrity(jar_path)
        print(f"APPLY {jar_path.name}: PATCHED ({len(raw_class)} -> {len(patched_bytes)} B)")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
