#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ArsNouveau-Suite-26.4.jar (MC 26.4).

Composes cleanly on top of all prior Ars Nouveau patchers (`#302`, `#312`, `#313`,
`#342`, `p3o`, `run15_mobs`).

Fixes P1 BlockEntity client-sync regression across ~68 Ars Nouveau tiles:
- In MC 26.4, `ClientboundBlockEntityDataPacket.create(BlockEntity)` calls
  `BlockEntity.getUpdateTag(HolderGetter$Provider)`, whose default implementation
  returns an empty `CompoundTag()`.
- `com/hollingsworth/arsnouveau/common/block/tile/ModdedTile` (the base class of
  `SingleItemTile`, `EnchantingApparatusTile`, `ArcanePedestalTile`,
  `AbstractSourceMachine` -> `ImbuementTile`, `ScribesTile`, `AlterationTile`,
  `ItemDetectorTile`, `MobJarTile`, `PotionJarTile`, `SourceJarTile`,
  `WixieCauldronTile`, `EnchantingWixieCauldronTile`, etc.) overrides
  `getUpdatePacket()` to return `ClientboundBlockEntityDataPacket.create(this)`
  but NEVER overrides `getUpdateTag(HolderGetter$Provider)`.
- As a result, every `updateBlock()` and chunk sync delivered an empty `{}` tag
  to the client, causing `loadAdditional` to reset `this.stack = ItemStack.EMPTY`
  (leaving Enchanting Apparatus, Imbuement Chamber, Arcane Pedestals, Scribes
  Table, Mob Jars, etc. completely empty on the client even though the server
  and Jade HUD show the stored items).
- Adds the exact same 3-instruction override already present on `RepositoryTile`
  and `WarpNexusTile`:
      public CompoundTag getUpdateTag(HolderGetter$Provider registries) {
          return this.saveCustomOnly(registries);
      }

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only
(no COMPUTE_FRAMES / EXPAND_FRAMES).
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, and ZIP_STORED
preserved on all nested `META-INF/jarjar/*.jar` entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/hollingsworth/arsnouveau/common/block/tile/ModdedTile.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ArsModdedTileUpdateTagPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MODDED_TILE_REL = "com/hollingsworth/arsnouveau/common/block/tile/ModdedTile.class";
    static final String MODDED_TILE_OWNER = "com/hollingsworth/arsnouveau/common/block/tile/ModdedTile";
    static final String BLOCK_ENTITY_OWNER = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String UPDATE_TAG_DESC = "(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;";
    static final String UPDATE_PKT_DESC = "()Lnet/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket;";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21ArsModdedTileUpdateTagPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        System.exit(patchModdedTile(inDir, outDir, apply));
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
                continue;
            }
            list.add(n);
        }
        return list;
    }

    static int patchModdedTile(Path inDir, Path outDir, boolean apply) throws Exception {
        Path p = inDir.resolve(MODDED_TILE_REL);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + MODDED_TILE_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!MODDED_TILE_OWNER.equals(cn.name) || !BLOCK_ENTITY_OWNER.equals(cn.superName)) {
            System.err.println("PRECOND_FAIL: unexpected ModdedTile hierarchy " + cn.name + " extends " + cn.superName);
            return RC_PRECOND_FAIL;
        }
        if (findMethod(cn, "getUpdatePacket", UPDATE_PKT_DESC) == null) {
            System.err.println("PRECOND_FAIL: ModdedTile.getUpdatePacket missing");
            return RC_PRECOND_FAIL;
        }

        MethodNode existing = findMethod(cn, "getUpdateTag", UPDATE_TAG_DESC);
        if (existing != null) {
            List<AbstractInsnNode> ins = realInsns(existing);
            boolean ok = ins.size() == 4
                    && ins.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                    && ins.get(1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                    && ins.get(2) instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && MODDED_TILE_OWNER.equals(m2.owner)
                    && "saveCustomOnly".equals(m2.name)
                    && UPDATE_TAG_DESC.equals(m2.desc)
                    && ins.get(3).getOpcode() == Opcodes.ARETURN;
            if (ok) {
                return RC_OK;
            }
            System.err.println("PRECOND_FAIL: unexpected existing ModdedTile.getUpdateTag body size=" + ins.size());
            return RC_PRECOND_FAIL;
        }

        if (!apply) {
            return RC_NEEDS_PATCH;
        }

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getUpdateTag", UPDATE_TAG_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MODDED_TILE_OWNER, "saveCustomOnly", UPDATE_TAG_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path out = outDir.resolve(MODDED_TILE_REL);
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
        return RC_OK;
    }
}
'''


def find_jdk_tool(tool_name: str) -> str:
    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool_name)
    if found:
        return found
    raise FileNotFoundError(
        f"Could not locate {tool_name}. Set JAVA_HOME or ensure {tool_name} is on PATH."
    )


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    search_roots: list[pathlib.Path] = []
    if asm_dir is not None:
        search_roots.append(asm_dir)
    for env_key in ("OALGO_ASM_DIR", "ASM_JAR_DIR"):
        env_dir = os.environ.get(env_key)
        if env_dir:
            search_roots.append(pathlib.Path(env_dir))
    search_roots.append(pathlib.Path.home() / ".gradle" / "caches")
    search_roots.append(pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    found: dict[str, list[pathlib.Path]] = {"asm": [], "asm-tree": [], "asm-commons": []}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*-9.*.jar"):
            name = p.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-9."):
                found["asm"].append(p)
            elif name.startswith("asm-tree-9."):
                found["asm-tree"].append(p)
            elif name.startswith("asm-commons-9."):
                found["asm-commons"].append(p)
        if found["asm"] and found["asm-tree"]:
            break

    if not found["asm"] or not found["asm-tree"]:
        raise FileNotFoundError(
            "Could not locate OW2 ASM 9.x jars (asm-9.*.jar and asm-tree-9.*.jar). "
            "Pass --asm-dir or set OALGO_ASM_DIR."
        )
    result = [sorted(found["asm"])[-1], sorted(found["asm-tree"])[-1]]
    if found["asm-commons"]:
        result.append(sorted(found["asm-commons"])[-1])
    return result


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[pathlib.Path], javac_bin: str) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    src = work_dir / "V21ArsModdedTileUpdateTagPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [javac_bin, "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with exit code {res.returncode}")
    return work_dir


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def process_jar(
    jar_path: pathlib.Path,
    out_path: pathlib.Path | None,
    check_only: bool,
    asm_jars: list[pathlib.Path],
) -> int:
    if not jar_path.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {jar_path}\n")
        return 2

    javac_bin = find_jdk_tool("javac")
    java_bin = find_jdk_tool("java")

    with tempfile.TemporaryDirectory(prefix="ars_moddedtile_v21_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        cls_dir = compile_java_patcher(tmp_dir / "cls", asm_jars, javac_bin)
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing entry {rel} in {jar_path}\n")
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))

        cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            [java_bin, "-cp", cp, "V21ArsModdedTileUpdateTagPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2

        if check_only:
            return 1 if res.returncode == 1 else 0

        if res.returncode != 0:
            sys.stderr.write(f"PRECOND_FAIL: Java patcher exited with {res.returncode}\n")
            return 2

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            patched_file = out_dir / rel
            if patched_file.is_file():
                replacements[rel] = patched_file.read_bytes()

        target_out = out_path if out_path is not None else jar_path
        if not replacements and target_out.resolve() == jar_path.resolve():
            print(f"[noop] already patched: {target_out} sha256={sha256_file(target_out)}")
            return 0

        target_out.parent.mkdir(parents=True, exist_ok=True)
        stage_zip = tmp_dir / "repacked.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(stage_zip, "w") as zout:
            infos = sorted(zin.infolist(), key=lambda i: i.filename)
            seen: set[str] = set()
            for info in infos:
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.filename.startswith("META-INF/") and info.filename.endswith((".SF", ".DSA", ".RSA", ".EC")):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(filename=info.filename, date_time=ZIP_DT)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

        shutil.move(str(stage_zip), str(target_out))
        print(
            f"[patched] {target_out} ({target_out.stat().st_size:,} B) "
            f"entries={len(replacements)} sha256={sha256_file(target_out)}"
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Add ModdedTile.getUpdateTag(HolderGetter$Provider) to ArsNouveau-Suite-26.4.jar."
    )
    parser.add_argument("jar", type=pathlib.Path, help="Input ArsNouveau-Suite-26.4.jar")
    parser.add_argument("--output", "-o", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--check", action="store_true", help="Exit 0 if already patched, 1 if unpatched, 2 on precondition fail")
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    try:
        asm_jars = find_asm_jars(args.asm_dir)
    except FileNotFoundError as exc:
        sys.stderr.write(f"PRECOND_FAIL: {exc}\n")
        return 2

    return process_jar(args.jar, args.output, args.check, asm_jars)


if __name__ == "__main__":
    raise SystemExit(main())
