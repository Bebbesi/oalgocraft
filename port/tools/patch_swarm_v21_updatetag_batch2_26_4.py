#!/usr/bin/env python3
"""Deterministic ASM patcher adding MC 26.4 BlockEntity.getUpdateTag(HolderGetter$Provider)
overrides across 5 Wave 1A-2 JARs (9 BlockEntity classes).

In MC 26.4, BlockEntity.getUpdateTag changed its parameter type from
HolderLookup$Provider to HolderGetter$Provider, and ClientboundBlockEntityDataPacket.create(this)
reads getUpdateTag(HolderGetter$Provider) (whose default returns an empty CompoundTag).
This tool adds the missing MC 26.4 getUpdateTag(HolderGetter$Provider) override to:

  --target alexsmobs  (AlexsMobs-Suite-26.4.jar):
      - TileEntityCapsid -> saveWithoutMetadata(HolderGetter$Provider)
  --target cataclysm  (Cataclysm-Suite-26.4.jar):
      - AltarOfAbyss_Block_Entity -> saveCustomOnly(HolderGetter$Provider)
      - AltarOfFire_Block_Entity -> saveCustomOnly(HolderGetter$Provider)
      - Boss_Respawn_Spawner_Block_Entity -> saveWithoutMetadata(HolderGetter$Provider)
  --target mcjty      (McJty-Suite-26.4.jar):
      - InvisibleMoverBE -> delegates to existing getUpdateTag((HolderLookup$Provider) null)
      - ShieldingTileEntity -> delegates to existing getUpdateTag((HolderLookup$Provider) null)
  --target iceandfire (IceAndFire-Suite-26.4.jar):
      - TileEntityDreadPortal -> saveCustomOnly(HolderGetter$Provider)
      - TileEntityJar -> saveCustomOnly(HolderGetter$Provider)
  --target kubejs     (kubejs-neoforge-26.4-8.0.6.jar):
      - KubeBlockEntity -> delegates to existing getUpdateTag((HolderLookup$Provider) null)

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only.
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

TARGETS: dict[str, list[str]] = {
    "alexsmobs": [
        "com/github/alexthe666/alexsmobs/tileentity/TileEntityCapsid.class",
    ],
    "cataclysm": [
        "com/github/L_Ender/cataclysm/blockentities/AltarOfAbyss_Block_Entity.class",
        "com/github/L_Ender/cataclysm/blockentities/AltarOfFire_Block_Entity.class",
        "com/github/L_Ender/cataclysm/blockentities/Boss_Respawn_Spawner_Block_Entity.class",
    ],
    "mcjty": [
        "mcjty/rftoolsbuilder/modules/mover/blocks/InvisibleMoverBE.class",
        "mcjty/rftoolsbuilder/modules/shield/blocks/ShieldingTileEntity.class",
    ],
    "iceandfire": [
        "com/github/alexthe666/iceandfire/entity/tile/TileEntityDreadPortal.class",
        "com/github/alexthe666/iceandfire/entity/tile/TileEntityJar.class",
    ],
    "kubejs": [
        "dev/latvian/mods/kubejs/block/entity/KubeBlockEntity.class",
    ],
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class UpdateTagBatch2Patcher implements Opcodes {
    private static final String DESC_26_4 =
            "(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;";
    private static final String DESC_LEGACY =
            "(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/nbt/CompoundTag;";

    private static final String CLS_CAPSID = "com/github/alexthe666/alexsmobs/tileentity/TileEntityCapsid";
    private static final String CLS_ABYSS = "com/github/L_Ender/cataclysm/blockentities/AltarOfAbyss_Block_Entity";
    private static final String CLS_FIRE = "com/github/L_Ender/cataclysm/blockentities/AltarOfFire_Block_Entity";
    private static final String CLS_SPAWNER =
            "com/github/L_Ender/cataclysm/blockentities/Boss_Respawn_Spawner_Block_Entity";
    private static final String CLS_MOVER = "mcjty/rftoolsbuilder/modules/mover/blocks/InvisibleMoverBE";
    private static final String CLS_SHIELD = "mcjty/rftoolsbuilder/modules/shield/blocks/ShieldingTileEntity";
    private static final String CLS_PORTAL = "com/github/alexthe666/iceandfire/entity/tile/TileEntityDreadPortal";
    private static final String CLS_JAR = "com/github/alexthe666/iceandfire/entity/tile/TileEntityJar";
    private static final String CLS_KUBE = "dev/latvian/mods/kubejs/block/entity/KubeBlockEntity";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: UpdateTagBatch2Patcher <target> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = processTarget(target, dir, apply);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("ASM_PATCHED_CLASSES=" + pending);
    }

    private static int processTarget(String target, Path dir, boolean apply) throws IOException {
        List<String> classes = switch (target) {
            case "alexsmobs" -> List.of(CLS_CAPSID);
            case "cataclysm" -> List.of(CLS_ABYSS, CLS_FIRE, CLS_SPAWNER);
            case "mcjty" -> List.of(CLS_MOVER, CLS_SHIELD);
            case "iceandfire" -> List.of(CLS_PORTAL, CLS_JAR);
            case "kubejs" -> List.of(CLS_KUBE);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        };
        int changed = 0;
        for (String cls : classes) {
            Path p = dir.resolve(cls + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("Missing class: " + cls);
                System.exit(2);
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            if (patchClass(cn)) {
                changed++;
                if (apply) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    Files.write(p, cw.toByteArray());
                }
            }
        }
        return changed;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean patchClass(ClassNode cn) {
        if (hasMethod(cn, "getUpdateTag", DESC_26_4)) {
            return false;
        }
        MethodNode mn = new MethodNode(ACC_PUBLIC, "getUpdateTag", DESC_26_4, null, null);
        switch (cn.name) {
            case CLS_CAPSID, CLS_SPAWNER -> {
                if (!hasMethod(cn, "getUpdateTag", DESC_LEGACY)) {
                    System.err.println("Expected legacy getUpdateTag in " + cn.name);
                    System.exit(2);
                }
                mn.instructions.add(new VarInsnNode(ALOAD, 0));
                mn.instructions.add(new VarInsnNode(ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(
                        INVOKEVIRTUAL, cn.name, "saveWithoutMetadata", DESC_26_4, false));
                mn.instructions.add(new InsnNode(ARETURN));
            }
            case CLS_ABYSS, CLS_FIRE -> {
                if (!hasMethod(cn, "getUpdateTag", DESC_LEGACY)) {
                    System.err.println("Expected legacy getUpdateTag in " + cn.name);
                    System.exit(2);
                }
                mn.instructions.add(new VarInsnNode(ALOAD, 0));
                mn.instructions.add(new VarInsnNode(ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(
                        INVOKEVIRTUAL, cn.name, "saveCustomOnly", DESC_26_4, false));
                mn.instructions.add(new InsnNode(ARETURN));
            }
            case CLS_PORTAL, CLS_JAR -> {
                mn.instructions.add(new VarInsnNode(ALOAD, 0));
                mn.instructions.add(new VarInsnNode(ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(
                        INVOKEVIRTUAL, cn.name, "saveCustomOnly", DESC_26_4, false));
                mn.instructions.add(new InsnNode(ARETURN));
            }
            case CLS_MOVER, CLS_SHIELD, CLS_KUBE -> {
                if (!hasMethod(cn, "getUpdateTag", DESC_LEGACY)) {
                    System.err.println("Expected legacy getUpdateTag in " + cn.name);
                    System.exit(2);
                }
                // Legacy implementation ignores its HolderLookup$Provider parameter completely;
                // delegate directly to preserve exact upstream sync logic.
                mn.instructions.add(new VarInsnNode(ALOAD, 0));
                mn.instructions.add(new InsnNode(ACONST_NULL));
                mn.instructions.add(new MethodInsnNode(
                        INVOKEVIRTUAL, cn.name, "getUpdateTag", DESC_LEGACY, false));
                mn.instructions.add(new InsnNode(ARETURN));
            }
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        cn.methods.add(mn);
        return true;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        repo_root.parent / "_build",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        candidates = sorted(
            root.rglob("asm-*.jar"),
            key=lambda p: tuple(int(x) for x in p.stem.rsplit("-", 1)[-1].split(".") if x.isdigit()),
            reverse=True,
        )
        for candidate in candidates:
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif (
                name.startswith("asm-")
                and not any(
                    name.startswith(p)
                    for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
                )
                and asm_core is None
            ):
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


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
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(target: str, mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "UpdateTagBatch2Patcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "UpdateTagBatch2Patcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".updatetag2_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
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
        description="Add MC 26.4 BlockEntity.getUpdateTag(HolderGetter$Provider) overrides (Batch 2)"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod target")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply overrides deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    required_entries = TARGETS[args.target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in required_entries:
            if req not in names:
                print(f"ERROR: {jar_path.name} missing {req} for target {args.target}", file=sys.stderr)
                return 2
        extracted = {req: zf.read(req) for req in required_entries}

    with tempfile.TemporaryDirectory(prefix=f"updatetag2_{args.target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(args.target, "check", work_dir)
        if rc_check not in (0, 1):
            return 2
        pending = rc_check == 1

        if args.check:
            status = "pending" if pending else "up-to-date"
            print(f"{jar_path.name} [{args.target}]: {status}")
            return 1 if pending else 0

        if not pending:
            print(f"{jar_path.name} [{args.target}]: already up-to-date")
            return 0

        rc_apply = run_asm(args.target, "apply", work_dir)
        if rc_apply != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for entry, orig in extracted.items():
            updated = (work_dir / entry).read_bytes()
            if updated != orig:
                replacements[entry] = updated

        rewrite_jar_deterministic(jar_path, replacements)
        print(f"{jar_path.name} [{args.target}]: patched {len(replacements)} class(es)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
