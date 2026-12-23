#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing DistantHorizonsSeedGen
`IllegalStateException: Tried to biome check an unregistered feature` errors on
`DH-World Gen Thread` in MC 26.4.

Root cause:
  `mobius/seedrenderer/dh/TreeGrower.growPlaced` and `TreeGrower.paint` invoke
  `PlacedFeature.place(WorldGenLevel, ChunkGenerator, RandomSource, BlockPos)`,
  which in MC 26.4 creates `new FeaturePlacer(level, gen).place(this, random, pos)`
  with `biomeCheck = false` (`PlacementContext.topFeature() == Optional.empty()`).
  Any PlacedFeature containing `BiomeFilter.biome()` (e.g.
  `upgrade_aquatic:prismarine_coral`, `environmental:flower_cartwheel`,
  `supplementaries:shore_barnacles`, `supplementaries:ocean_barnacles`,
  `macabre:small_horn`) then throws
  `IllegalStateException: Tried to biome check an unregistered feature` and is
  skipped during Distant Horizons LOD generation.

Fix (idempotent, deterministic):
  1. Injects `private static boolean oalgo$placeWithBiomeCheck(PlacedFeature,
     WorldGenLevel, ChunkGenerator, RandomSource, BlockPos)` into
     `mobius/seedrenderer/dh/TreeGrower`, calling
     `new FeaturePlacer(level, gen).placeWithBiomeCheck(pf, random, pos)`.
  2. Rewrites both `PlacedFeature.place(...)` call sites in `TreeGrower.growPlaced`
     and `TreeGrower.paint` to `oalgo$placeWithBiomeCheck(...)`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only,
verified with CheckClassAdapter + BasicVerifier before emitting class bytes.
Preserves prior DHSeedGen patchers (`v21_seedgen` and `v21_dh_seedgen_perf`).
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

TARGET_ENTRY = "mobius/seedrenderer/dh/TreeGrower.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class V23DhSeedGenBiomeCheckPatcher implements Opcodes {
    private static final String TREE_GROWER = "mobius/seedrenderer/dh/TreeGrower";
    private static final String PLACED_FEATURE = "net/minecraft/world/level/levelgen/placement/PlacedFeature";
    private static final String FEATURE_PLACER = "net/minecraft/world/level/levelgen/placement/FeaturePlacer";
    private static final String WORLD_GEN_LEVEL = "net/minecraft/world/level/WorldGenLevel";
    private static final String CHUNK_GEN = "net/minecraft/world/level/chunk/ChunkGenerator";
    private static final String RANDOM = "net/minecraft/util/RandomSource";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";

    private static final String PLACE_DESC =
            "(L" + WORLD_GEN_LEVEL + ";L" + CHUNK_GEN + ";L" + RANDOM + ";L" + BLOCK_POS + ";)Z";
    private static final String HELPER_NAME = "oalgo$placeWithBiomeCheck";
    private static final String HELPER_DESC =
            "(L" + PLACED_FEATURE + ";L" + WORLD_GEN_LEVEL + ";L" + CHUNK_GEN + ";L" + RANDOM + ";L" + BLOCK_POS + ";)Z";
    private static final String FP_INIT_DESC = "(L" + WORLD_GEN_LEVEL + ";L" + CHUNK_GEN + ";)V";
    private static final String FP_PLACE_DESC = "(L" + PLACED_FEATURE + ";L" + RANDOM + ";L" + BLOCK_POS + ";)Z";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: V23DhSeedGenBiomeCheckPatcher <check|apply> <TreeGrower.class>");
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
        if (!TREE_GROWER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
                break;
            }
        }

        int directCalls = 0;
        int helperCalls = 0;
        for (MethodNode mn : cn.methods) {
            if (!("growPlaced".equals(mn.name) || "paint".equals(mn.name))) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (PLACED_FEATURE.equals(mi.owner)
                            && "place".equals(mi.name)
                            && PLACE_DESC.equals(mi.desc)) {
                        directCalls++;
                        if (apply) {
                            mi.setOpcode(INVOKESTATIC);
                            mi.owner = TREE_GROWER;
                            mi.name = HELPER_NAME;
                            mi.desc = HELPER_DESC;
                            mi.itf = false;
                        }
                    } else if (TREE_GROWER.equals(mi.owner)
                            && HELPER_NAME.equals(mi.name)
                            && HELPER_DESC.equals(mi.desc)) {
                        helperCalls++;
                    }
                }
            }
        }

        if (directCalls + helperCalls != 2) {
            System.err.println(
                    "Expected 2 PlacedFeature.place call sites in growPlaced/paint, found "
                            + (directCalls + helperCalls));
            System.exit(2);
        }

        int pending = directCalls + (hasHelper ? 0 : 1);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }

        if (pending > 0) {
            if (!hasHelper) {
                MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
                helper.instructions.add(new TypeInsnNode(NEW, FEATURE_PLACER));
                helper.instructions.add(new InsnNode(DUP));
                helper.instructions.add(new VarInsnNode(ALOAD, 1));
                helper.instructions.add(new VarInsnNode(ALOAD, 2));
                helper.instructions.add(new MethodInsnNode(INVOKESPECIAL, FEATURE_PLACER, "<init>", FP_INIT_DESC, false));
                helper.instructions.add(new VarInsnNode(ALOAD, 0));
                helper.instructions.add(new VarInsnNode(ALOAD, 3));
                helper.instructions.add(new VarInsnNode(ALOAD, 4));
                helper.instructions.add(new MethodInsnNode(
                        INVOKEVIRTUAL, FEATURE_PLACER, "placeWithBiomeCheck", FP_PLACE_DESC, false));
                helper.instructions.add(new InsnNode(IRETURN));
                cn.methods.add(helper);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(out);
            Files.write(p, out);
        }
        System.out.println("ASM_REWRITTEN_CALLS=" + directCalls + " HELPER_ADDED=" + (!hasHelper));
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
    src = work_dir / "V23DhSeedGenBiomeCheckPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "V23DhSeedGenBiomeCheckPatcher", mode, str(class_path)],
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
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".v23_dhsg_", suffix=".jar", dir=str(jar_path.parent))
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
        description="Route DHSeedGen TreeGrower PlacedFeature.place calls through FeaturePlacer.placeWithBiomeCheck"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    parser.add_argument("jar", type=pathlib.Path, help="Path to DistantHorizonsSeedGen JAR")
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

    with tempfile.TemporaryDirectory(prefix="v23_dhsg_") as td:
        work_dir = pathlib.Path(td)
        cls_path = work_dir / "TreeGrower.class"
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
