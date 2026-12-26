#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher addressing the remaining 6
DistantHorizonsSeedGen 0.9.1 unconditional mixins not covered by
`patch_dh_seedgen_perf_fix_26_4.py` (PR #955).

Run after `patch_dh_seedgen_perf_fix_26_4.py`, which gates `ReloadCoalesceMixin`,
`PropagateCoalesceMixin`, `WorldGenSpeedGateMixin`,
`SeedSharing.tellServerWhatWeHave`, and `SeedWorldGenBinding.onLevelLoad`
(and lowers `ReloadCoalescer` delays from 2500/8000 ms to 150/500 ms).

Targets `DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar`:
  1. `seedrenderer.dh.mixins.json`:
     Removes the 4 remaining harmful unconditional DH override mixins:
       - RenderThreadBudgetMixin    (4x render-thread upload budget: 50% -> 200% of frame)
       - GeneratorBusyMixin         (2x in-flight worldgen backlog)
       - FullDataSourceV2RepoMixin  (unconditional 64 MB caches + global synchronized locks)
       - RepoWriteInvalidationMixin (cache invalidation + 2nd SQLite JDBC checkpoint connection)
     Keeps the `.class` files intact in the jar so `DhMixinCompatibility` (which reads
     `DhMixinPlugin.REQUIRES` via bytecode lookup) stays satisfied for `ReloadCoalesceMixin`.
     (`ReloadCoalesceMixin` itself does not invoke any method injected by
     `FullDataSourceV2RepoMixin`, and `SqliteTuningMixin` stays skipped on DH 3.4.1
     via `DhMixinPlugin.SUPERSEDED_BY -> EDhApiDatabaseSyncMode`.)
  2. `mobius/seedrenderer/mixin/dh/ClientRetrievalMixin.seedrenderer$drawItHereInstead(...)V`
     and `mobius/seedrenderer/mixin/dh/ClientGenerationGateMixin.seedrenderer$nothingToWaitFor(...)V`:
     Inserts `if (!SeedGenConfig.get().enabled) return;` at entry so SeedGen never
     intercepts DH client retrieval even when a server shares a seed.

Uses OW2 ASM 9.x with `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
and explicit `F_NEW` FrameNodes (never `COMPUTE_FRAMES`), verified by
`CheckClassAdapter` + `Analyzer<BasicValue>(new BasicVerifier())`.
Deterministic ZIP layout (sorted entries, 1980-01-01 00:00:00 timestamps,
ZIP_STORED for directories and `META-INF/jarjar/*.jar`, signatures stripped).
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

ZIP_DT = (1980, 1, 1, 0, 0, 0)

MIXIN_JSON = "seedrenderer.dh.mixins.json"
REMOVED_MIXINS: tuple[str, ...] = (
    "RenderThreadBudgetMixin",
    "GeneratorBusyMixin",
    "FullDataSourceV2RepoMixin",
    "RepoWriteInvalidationMixin",
)
REMOVED_MIXIN_SET = frozenset(REMOVED_MIXINS)

TARGET_CLASSES: tuple[str, ...] = (
    "mobius/seedrenderer/mixin/dh/ClientRetrievalMixin.class",
    "mobius/seedrenderer/mixin/dh/ClientGenerationGateMixin.class",
)

JAVA_PATCHER_SOURCE = r"""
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
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W5SeedGenGatingPatcher implements Opcodes {
    private static final String CFG_OWNER = "mobius/seedrenderer/config/SeedGenConfig";
    private static final String CFG_GET_DESC = "()L" + CFG_OWNER + ";";
    private static final String CIR_OWNER = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    private static final String CLIENT_TERRAIN = "mobius/seedrenderer/dh/ClientTerrain";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: W5SeedGenGatingPatcher <check|apply> <extractDir>");
            System.exit(2);
        }
        boolean apply;
        if ("apply".equals(args[0])) {
            apply = true;
        } else if ("check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        Path dir = Path.of(args[1]);
        int pending = 0;

        pending += patchVoidEntryGuard(
                dir.resolve("mobius/seedrenderer/mixin/dh/ClientRetrievalMixin.class"),
                "seedrenderer$drawItHereInstead",
                "(JBL" + CIR_OWNER + ";)V",
                new Object[] {
                    "mobius/seedrenderer/mixin/dh/ClientRetrievalMixin",
                    LONG,
                    INTEGER,
                    CIR_OWNER
                },
                CLIENT_TERRAIN,
                "generate",
                "(JB)Ljava/util/concurrent/CompletableFuture;",
                INVOKESTATIC,
                apply);

        pending += patchVoidEntryGuard(
                dir.resolve("mobius/seedrenderer/mixin/dh/ClientGenerationGateMixin.class"),
                "seedrenderer$nothingToWaitFor",
                "(L" + CIR_OWNER + ";)V",
                new Object[] {
                    "mobius/seedrenderer/mixin/dh/ClientGenerationGateMixin",
                    CIR_OWNER
                },
                CLIENT_TERRAIN,
                "drawingHere",
                "()Z",
                INVOKESTATIC,
                apply);

        System.out.println("CLASS_PENDING=" + pending);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean hasEnabledGuardAtEntry(MethodNode mn) {
        AbstractInsnNode n1 = nextReal(mn.instructions.getFirst());
        if (!(n1 instanceof MethodInsnNode mi)
                || mi.getOpcode() != INVOKESTATIC
                || !CFG_OWNER.equals(mi.owner)
                || !"get".equals(mi.name)
                || !CFG_GET_DESC.equals(mi.desc)) {
            return false;
        }
        AbstractInsnNode n2 = nextReal(mi.getNext());
        if (!(n2 instanceof FieldInsnNode fi)
                || fi.getOpcode() != GETFIELD
                || !CFG_OWNER.equals(fi.owner)
                || !"enabled".equals(fi.name)
                || !"Z".equals(fi.desc)) {
            return false;
        }
        AbstractInsnNode n3 = nextReal(fi.getNext());
        if (!(n3 instanceof JumpInsnNode ji) || ji.getOpcode() != IFNE) {
            return false;
        }
        AbstractInsnNode n4 = nextReal(ji.getNext());
        if (!(n4 instanceof InsnNode ret) || ret.getOpcode() != RETURN) {
            return false;
        }
        AbstractInsnNode target = nextReal(ji.label);
        return target != null && target == nextReal(ret.getNext());
    }

    private static boolean containsMethodCall(
            MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static int patchVoidEntryGuard(
            Path classPath,
            String methodName,
            String methodDesc,
            Object[] entryLocals,
            String expectedOwner,
            String expectedName,
            String expectedDesc,
            int expectedOpcode,
            boolean apply) throws Exception {
        ClassNode cn = readClassExpanded(classPath);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
            throw new IllegalStateException("Unexpected abstract/native method: " + cn.name + "." + methodName);
        }
        if (hasEnabledGuardAtEntry(mn)) {
            System.out.println("ALREADY_PATCHED " + cn.name + "." + methodName + methodDesc);
            return 0;
        }
        if (!containsMethodCall(mn, expectedOpcode, expectedOwner, expectedName, expectedDesc)) {
            throw new IllegalStateException(
                    "Precondition failed: " + cn.name + "." + methodName
                    + " missing expected call " + expectedOwner + "." + expectedName + expectedDesc);
        }
        if (!apply) {
            System.out.println("NEEDS_PATCH " + cn.name + "." + methodName + methodDesc);
            return 1;
        }

        LabelNode cont = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(INVOKESTATIC, CFG_OWNER, "get", CFG_GET_DESC, false));
        prefix.add(new FieldInsnNode(GETFIELD, CFG_OWNER, "enabled", "Z"));
        prefix.add(new JumpInsnNode(IFNE, cont));
        prefix.add(new InsnNode(RETURN));
        prefix.add(cont);
        prefix.add(new FrameNode(F_NEW, entryLocals.length, entryLocals, 0, new Object[0]));

        mn.instructions.insert(prefix);
        byte[] out = writeAndVerify(cn);
        Files.write(classPath, out);
        System.out.println("PATCHED " + cn.name + "." + methodName + methodDesc);
        return 1;
    }

    private static ClassNode readClassExpanded(Path p) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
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

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader crCheck = new ClassReader(out);
        crCheck.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyNode.name, mn);
        }
        return out;
    }
}
"""


def patch_mixin_json(raw: bytes) -> tuple[bytes, list[str]]:
    obj = json.loads(raw.decode("utf-8"))
    mixins = obj.get("mixins")
    if not isinstance(mixins, list):
        raise ValueError(f"{MIXIN_JSON} missing 'mixins' list")
    removed = [m for m in mixins if m in REMOVED_MIXIN_SET]
    if not removed:
        return raw, []
    obj["mixins"] = [m for m in mixins if m not in REMOVED_MIXIN_SET]
    text = json.dumps(obj, indent=2) + "\n"
    return text.encode("utf-8"), removed


def run_asm_patcher(
    mode: str,
    work_dir: pathlib.Path,
    extract_dir: pathlib.Path,
    asm_dir: str | None,
) -> tuple[int, int]:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "W5SeedGenGatingPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(comp.stderr.decode("utf-8", errors="replace"))
        return 2, 0

    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "W5SeedGenGatingPatcher", mode, str(extract_dir)],
        capture_output=True,
    )
    stdout = res.stdout.decode("utf-8", errors="replace")
    stderr = res.stderr.decode("utf-8", errors="replace")
    if stdout:
        sys.stdout.write(stdout)
    if stderr:
        sys.stderr.write(stderr)

    pending = 0
    for line in stdout.splitlines():
        if line.startswith("CLASS_PENDING="):
            pending = int(line.split("=", 1)[1].strip())
    return res.returncode, pending


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".w5_sg_gate_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        entries: list[tuple[zipfile.ZipInfo, bytes]] = []
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                entries.append((info, data))

        entries.sort(key=lambda item: item[0].filename)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info, data in entries:
                out_info = zipfile.ZipInfo(info.filename, date_time=ZIP_DT)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                if info.is_dir() or (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)

        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Remove the 4 remaining unconditional DH override mixins from DistantHorizonsSeedGen 0.9.1 "
            "and gate ClientRetrievalMixin + ClientGenerationGateMixin behind SeedGenConfig.enabled."
        )
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    mode_group.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    parser.add_argument("jar", help="Path to DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    jar_path = pathlib.Path(args.jar).resolve()
    if not jar_path.is_file():
        sys.stderr.write(f"JAR not found: {jar_path}\n")
        return 2

    with tempfile.TemporaryDirectory(prefix="w5_sg_gate_") as td:
        work_dir = pathlib.Path(td)
        extract_dir = work_dir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [e for e in (MIXIN_JSON, *TARGET_CLASSES) if e not in names]
            if missing:
                sys.stderr.write(f"Missing required entries in {jar_path.name}: {missing}\n")
                return 2
            mixin_bytes, removed = patch_mixin_json(zf.read(MIXIN_JSON))
            for entry in TARGET_CLASSES:
                dst = extract_dir / entry
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(entry))

        if removed:
            print(f"{'REMOVING' if args.apply else 'NEEDS_PATCH'} {MIXIN_JSON}: {removed}")
        else:
            print(f"ALREADY_PATCHED {MIXIN_JSON}")

        mode = "apply" if args.apply else "check"
        rc, class_pending = run_asm_patcher(mode, work_dir, extract_dir, args.asm_dir)

        if args.check:
            if rc not in (0, 1):
                return rc
            total_pending = class_pending + (1 if removed else 0)
            print(f"TOTAL_PENDING={total_pending}")
            return 1 if total_pending > 0 else 0

        if rc != 0:
            return rc

        replacements: dict[str, bytes] = {}
        if removed:
            replacements[MIXIN_JSON] = mixin_bytes
        if class_pending > 0:
            for entry in TARGET_CLASSES:
                replacements[entry] = (extract_dir / entry).read_bytes()

        if replacements:
            rewrite_jar_deterministic(jar_path, replacements)
            print(f"WROTE {jar_path} sha256={sha256_file(jar_path)}")
        else:
            print(f"UP_TO_DATE {jar_path} sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
