#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing P0 client CTD in Eternal Starlight
(`IllegalStateException: Tried to access entity ID before ID assignment` at
`Entity.getId` <- `ItemModelResolver.updateForLiving` <- `FreezeRenderer` <-
`MechanicalSpawnerRenderer.extractRenderState`).

Root cause:
  `cn/leolezury/eternalstarlight/common/block/entity/MechanicalSpawner.getOrCreateDisplayEntity`
  loads the spawner's client display entity via `EntityType.loadEntityRecursive(..., EntityProcessor.NOP)`
  instead of MC 26.4's `BaseSpawner.SET_DISPLAY_ENTITY_ID` (`entity -> { entity.setId(-1); return entity; }`),
  leaving `Entity.id == 0`. When any mob with held items (e.g. `Freeze`) is rendered inside a
  Mechanical Spawner, `ItemModelResolver.updateForLiving` calls `entity.getId()` and crashes.

Fix (idempotent, deterministic):
  Replaces `GETSTATIC net/minecraft/world/entity/EntityProcessor.NOP` in
  `MechanicalSpawner.getOrCreateDisplayEntity(Level, BlockPos)` with
  `GETSTATIC net/minecraft/world/level/BaseSpawner.SET_DISPLAY_ENTITY_ID`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

TARGET_ENTRY = "cn/leolezury/eternalstarlight/common/block/entity/MechanicalSpawner.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class V23EternalStarlightSpawnerIdPatcher implements Opcodes {
    private static final String TARGET_OWNER =
            "cn/leolezury/eternalstarlight/common/block/entity/MechanicalSpawner";
    private static final String METHOD_NAME = "getOrCreateDisplayEntity";
    private static final String METHOD_DESC =
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/entity/Entity;";

    private static final String PROC_DESC = "Lnet/minecraft/world/entity/EntityProcessor;";
    private static final String OLD_OWNER = "net/minecraft/world/entity/EntityProcessor";
    private static final String OLD_NAME = "NOP";
    private static final String NEW_OWNER = "net/minecraft/world/level/BaseSpawner";
    private static final String NEW_NAME = "SET_DISPLAY_ENTITY_ID";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: V23EternalStarlightSpawnerIdPatcher <check|apply> <MechanicalSpawner.class>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path p = Path.of(args[1]);
        if (!Files.isRegularFile(p)) {
            System.err.println("Missing class: " + p);
            System.exit(2);
        }

        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!TARGET_OWNER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (METHOD_NAME.equals(mn.name) && METHOD_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("Missing method: " + TARGET_OWNER + "#" + METHOD_NAME + METHOD_DESC);
            System.exit(2);
        }

        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && PROC_DESC.equals(fi.desc)) {
                if (OLD_OWNER.equals(fi.owner) && OLD_NAME.equals(fi.name)) {
                    unpatched++;
                    if (apply) {
                        fi.owner = NEW_OWNER;
                        fi.name = NEW_NAME;
                    }
                } else if (NEW_OWNER.equals(fi.owner) && NEW_NAME.equals(fi.name)) {
                    patched++;
                }
            }
        }

        if (unpatched + patched != 1) {
            System.err.println(
                    "Expected 1 EntityProcessor field ref in getOrCreateDisplayEntity, found "
                            + (unpatched + patched));
            System.exit(2);
        }

        if (!apply) {
            System.exit(unpatched > 0 ? 1 : 0);
        }

        if (unpatched > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(out);
            Files.write(p, out);
        }
        System.out.println("ASM_PATCHED_SITES=" + unpatched);
    }

    private static void verifyClassBytes(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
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
    }
}
"""


def find_asm_jars(asm_dir: str | None = None) -> list[pathlib.Path]:
    required_prefixes = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    if not asm_dir:
        env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
        if env_cp:
            parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
            if all(p.is_file() for p in parts) and len(parts) >= 4:
                return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots: list[pathlib.Path] = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    else:
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            search_roots.append(
                pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"
            )
        search_roots.extend(
            [
                pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
                repo_root.parent / "_build",
            ]
        )

    for root in search_roots:
        if not root.is_dir():
            continue
        by_prefix: dict[str, pathlib.Path] = {}
        for candidate in sorted(root.rglob("asm*.jar")):
            name = candidate.name
            if "-sources" in name or "-javadoc" in name:
                continue
            for pfx in required_prefixes:
                if name.startswith(pfx):
                    by_prefix[pfx] = candidate
        if all(pfx in by_prefix for pfx in required_prefixes):
            return [by_prefix[pfx] for pfx in required_prefixes]

    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    for base in (
        repo_root.parent / "_build" / "jdk25" / "bin",
        pathlib.Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ):
        javac = base / ("javac.exe" if os.name == "nt" else "javac")
        java = base / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    raise RuntimeError("Could not locate javac/java on PATH, JAVA_HOME, or _build/jdk25")


def run_asm(mode: str, work_dir: pathlib.Path, class_path: pathlib.Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "V23EternalStarlightSpawnerIdPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "V23EternalStarlightSpawnerIdPatcher", mode, str(class_path)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def is_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    up = name.upper()
    return up.endswith(".SF") or up.endswith(".RSA") or up.endswith(".DSA") or up.endswith(".EC")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".v23_es_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_sig_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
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
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Use BaseSpawner.SET_DISPLAY_ENTITY_ID in Eternal Starlight MechanicalSpawner"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    parser.add_argument("jar", type=pathlib.Path, help="Path to eternalstarlight-26.4.jar")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            print(f"ERROR: {jar_path.name} missing {TARGET_ENTRY}", file=sys.stderr)
            return 2
        orig = zf.read(TARGET_ENTRY)

    with tempfile.TemporaryDirectory(prefix="v23_es_") as td:
        work_dir = pathlib.Path(td)
        cls_path = work_dir / "MechanicalSpawner.class"
        cls_path.write_bytes(orig)

        rc_check = run_asm("check", work_dir, cls_path, args.asm_dir)
        if rc_check not in (0, 1):
            return 2
        pending = rc_check == 1

        if args.check:
            print(f"{jar_path.name}: {'pending' if pending else 'up-to-date'}")
            return 1 if pending else 0

        if not pending:
            print(f"{jar_path.name}: already up-to-date")
            return 0

        rc_apply = run_asm("apply", work_dir, cls_path, args.asm_dir)
        if rc_apply != 0:
            return 2

        updated = cls_path.read_bytes()
        rewrite_jar_deterministic(jar_path, {TARGET_ENTRY: updated})
        print(f"{jar_path.name}: patched {TARGET_ENTRY}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
