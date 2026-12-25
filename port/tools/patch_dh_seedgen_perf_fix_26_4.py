#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher eliminating DistantHorizonsSeedGen DH-throttling
and wasted join/boot work when SeedGen is disabled (and bounding ReloadCoalescer when enabled).

Targets `DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar`:
  1. `mobius/seedrenderer/mixin/dh/ReloadCoalesceMixin.seedgen$captureReload`:
     Gates cancellation behind `SeedGenConfig.get().enabled` so Distant Horizons runs its
     native instant `LodQuadTree.queuePosToReload` (0 ms delay instead of 2.5-8.0s stall)
     whenever SeedGen is disabled.
  2. `mobius/seedrenderer/dh/ReloadCoalescer.{quietMs,maxHoldMs}`:
     Lowers default fallback delays from 2500 ms / 8000 ms to 150 ms / 500 ms.
  3. `mobius/seedrenderer/mixin/dh/PropagateCoalesceMixin.seedrenderer$widenPropagationPass`:
     Gates the 1000 ms propagation slowdown behind `SeedGenConfig.get().enabled`, restoring
     DH's native 250 ms propagation cadence when SeedGen is disabled.
  4. `mobius/seedrenderer/mixin/dh/WorldGenSpeedGateMixin.seedrenderer$yieldToRendering`:
     Gates the worldgen thread-pool override behind `SeedGenConfig.get().enabled`.
  5. `mobius/seedrenderer/net/SeedSharing.tellServerWhatWeHave`:
     Fast-returns when `!SeedGenConfig.get().enabled` so multiplayer join skips the ~3.8s
     `SeedRenderer-WorldgenInit` datapack + 447-biome reload.
  6. `mobius/seedrenderer/dh/SeedWorldGenBinding.onLevelLoad`:
     Fast-returns when `!SeedGenConfig.get().enabled` so boot skips spawning
     `SeedRenderer-LevelBind`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_SAME FrameNodes only,
verified with CheckClassAdapter + BasicVerifier before writing.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import find_asm_jars, find_java_tools as find_jdk_bin, is_signature_entry as is_sig_entry

TARGET_ENTRIES = [
    "mobius/seedrenderer/mixin/dh/ReloadCoalesceMixin.class",
    "mobius/seedrenderer/dh/ReloadCoalescer.class",
    "mobius/seedrenderer/mixin/dh/PropagateCoalesceMixin.class",
    "mobius/seedrenderer/mixin/dh/WorldGenSpeedGateMixin.class",
    "mobius/seedrenderer/net/SeedSharing.class",
    "mobius/seedrenderer/dh/SeedWorldGenBinding.class",
]

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class DhSeedGenPerfFixPatcher implements Opcodes {
    private static final String CFG_OWNER = "mobius/seedrenderer/config/SeedGenConfig";
    private static final String CFG_GET_DESC = "()L" + CFG_OWNER + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: DhSeedGenPerfFixPatcher <check|apply> <extractDir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        int pending = 0;

        pending += patchEnabledVoidGuard(
                dir.resolve("mobius/seedrenderer/mixin/dh/ReloadCoalesceMixin.class"),
                "seedgen$captureReload",
                "(JLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                apply);
        pending += patchReloadCoalescerDefaults(
                dir.resolve("mobius/seedrenderer/dh/ReloadCoalescer.class"),
                apply);
        pending += patchPropagateCoalesce(
                dir.resolve("mobius/seedrenderer/mixin/dh/PropagateCoalesceMixin.class"),
                apply);
        pending += patchEnabledVoidGuard(
                dir.resolve("mobius/seedrenderer/mixin/dh/WorldGenSpeedGateMixin.class"),
                "seedrenderer$yieldToRendering",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V",
                apply);
        pending += patchEnabledVoidGuard(
                dir.resolve("mobius/seedrenderer/net/SeedSharing.class"),
                "tellServerWhatWeHave",
                "()V",
                apply);
        pending += patchEnabledVoidGuard(
                dir.resolve("mobius/seedrenderer/dh/SeedWorldGenBinding.class"),
                "onLevelLoad",
                "(Lcom/seibel/distanthorizons/api/methods/events/sharedParameterObjects/DhApiEventParam;)V",
                apply);

        System.out.println("PENDING_SITES=" + pending);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
    }

    private static boolean hasEnabledGuardAtEntry(MethodNode mn) {
        AbstractInsnNode n = firstRealInsn(mn.instructions.getFirst());
        if (!(n instanceof MethodInsnNode mi)
                || mi.getOpcode() != INVOKESTATIC
                || !CFG_OWNER.equals(mi.owner)
                || !"get".equals(mi.name)
                || !CFG_GET_DESC.equals(mi.desc)) {
            return false;
        }
        AbstractInsnNode n2 = firstRealInsn(mi.getNext());
        if (!(n2 instanceof FieldInsnNode fi)
                || fi.getOpcode() != GETFIELD
                || !CFG_OWNER.equals(fi.owner)
                || !"enabled".equals(fi.name)
                || !"Z".equals(fi.desc)) {
            return false;
        }
        AbstractInsnNode n3 = firstRealInsn(fi.getNext());
        return n3 instanceof JumpInsnNode ji && ji.getOpcode() == IFNE;
    }

    private static AbstractInsnNode firstRealInsn(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static int patchEnabledVoidGuard(Path p, String methodName, String desc, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        MethodNode mn = findMethod(cn, methodName, desc);
        if (hasEnabledGuardAtEntry(mn)) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        LabelNode cont = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(INVOKESTATIC, CFG_OWNER, "get", CFG_GET_DESC, false));
        prefix.add(new FieldInsnNode(GETFIELD, CFG_OWNER, "enabled", "Z"));
        prefix.add(new JumpInsnNode(IFNE, cont));
        prefix.add(new InsnNode(RETURN));
        prefix.add(cont);
        prefix.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(prefix);
        writeVerifiedClass(p, cn);
        return 1;
    }

    private static int patchPropagateCoalesce(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        MethodNode mn = findMethod(cn, "seedrenderer$widenPropagationPass", "(J)J");
        if (hasEnabledGuardAtEntry(mn)) {
            return 0;
        }
        if (!apply) {
            return 1;
        }
        LabelNode cont = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(INVOKESTATIC, CFG_OWNER, "get", CFG_GET_DESC, false));
        prefix.add(new FieldInsnNode(GETFIELD, CFG_OWNER, "enabled", "Z"));
        prefix.add(new JumpInsnNode(IFNE, cont));
        prefix.add(new VarInsnNode(LLOAD, 1));
        prefix.add(new InsnNode(LRETURN));
        prefix.add(cont);
        prefix.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(prefix);
        writeVerifiedClass(p, cn);
        return 1;
    }

    private static int patchReloadCoalescerDefaults(Path p, boolean apply) throws Exception {
        ClassNode cn = readClass(p);
        MethodNode qm = findMethod(cn, "quietMs", "()J");
        MethodNode hm = findMethod(cn, "maxHoldMs", "()J");
        int pending = 0;
        pending += replaceLongConst(qm, 2500L, 150L, apply);
        pending += replaceLongConst(hm, 8000L, 500L, apply);
        if (apply && pending > 0) {
            writeVerifiedClass(p, cn);
        }
        return pending;
    }

    private static int replaceLongConst(MethodNode mn, long oldVal, long newVal, boolean apply) {
        boolean foundOld = false;
        boolean foundNew = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Long l) {
                if (l == oldVal) {
                    foundOld = true;
                    if (apply) {
                        ldc.cst = Long.valueOf(newVal);
                    }
                } else if (l == newVal) {
                    foundNew = true;
                }
            }
        }
        if (!foundOld && !foundNew) {
            throw new IllegalStateException("Expected constant " + oldVal + " or " + newVal + " in " + mn.name);
        }
        return foundOld ? 1 : 0;
    }

    private static ClassNode readClass(Path p) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void writeVerifiedClass(Path p, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode verifyNode = new ClassNode();
        cr.accept(verifyNode, 0);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyNode.name, mn);
        }
        Files.write(p, out);
    }
}
"""


def run_asm(mode: str, work_dir: pathlib.Path, extract_dir: pathlib.Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "DhSeedGenPerfFixPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "DhSeedGenPerfFixPatcher", mode, str(extract_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".dh_sg_perf_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_sig_entry(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
        with zipfile.ZipFile(tmp_path, "r") as ztest:
            bad = ztest.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after patch: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Gate DistantHorizonsSeedGen DH-throttling mixins & join/boot init behind SeedGenConfig.enabled"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if already patched, 1 if unpatched")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    parser.add_argument("--jar", required=True, help="Path to DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM jars")
    args = parser.parse_args(argv)

    jar_path = pathlib.Path(args.jar).resolve()
    if not jar_path.is_file():
        sys.stderr.write(f"JAR not found: {jar_path}\n")
        return 2

    with tempfile.TemporaryDirectory(prefix="dh_sg_perf_") as td:
        work_dir = pathlib.Path(td)
        extract_dir = work_dir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            for entry in TARGET_ENTRIES:
                if entry not in zf.namelist():
                    sys.stderr.write(f"Missing entry in JAR: {entry}\n")
                    return 2
                dst = extract_dir / entry
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(entry))

        mode = "apply" if args.apply else "check"
        rc = run_asm(mode, work_dir, extract_dir, args.asm_dir)
        if rc != 0:
            return rc

        if args.apply:
            replacements = {entry: (extract_dir / entry).read_bytes() for entry in TARGET_ENTRIES}
            rewrite_jar_deterministic(jar_path, replacements)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
