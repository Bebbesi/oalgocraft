#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for v1.0.21 Wave-2 Carpet P1 fixes.

Targets (pass --all with staging paths, or specific flags per JAR):
1. LetsDo-Suite-26.4.jar (farm_and_charm):
   `net/satisfy/farm_and_charm/core/util/GeneralUtil$GrowthSpeedUtil.init()` reflects
   `CropBlock.getGrowthSpeed(BlockState, LevelReader, BlockPos)` and `(Block, BlockGetter, BlockPos)`,
   both of which fail with NoSuchMethodException on NeoForge MC 26.4 where the actual signature is
   `CropBlock.getGrowthSpeed(BlockState, BlockGetter, BlockPos)F`.
   Patches the `LevelReader.class` literal in `init()` to `BlockGetter.class`.

2. Super Factory Manager (SFM)-MC26.4-4.34.0.jar:
   `ca/teamdman/sfm/common/config/SFMConfigReadWriter`:
   - `getConfigBasePath()` reflects removed NeoForge 1.21 `ServerLifecycleHooks.getServerConfigPath(MinecraftServer)`.
     Patches method name literal to NeoForge 26.4 `getSyncedConfigPath`.
   - `setConfigData(ModConfig, CommentedConfig)` reflects removed `ModConfig.setConfigData(CommentedConfig)`.
     Redirects cleanly to `updateActiveConfigAndFireReloadedEvent(modConfig, null, null, config)`.

3. buildinggadgets2-26.4.0.1.jar:
   Fixes 33 blockstate/model JSON files using legacy `buildinggadgets:` namespace and plural
   `blocks/`/`items/` prefixes (`buildinggadgets:blocks/effect_block` -> `buildinggadgets2:block/render_block`,
   `buildinggadgets:blocks/` -> `buildinggadgets2:block/`, `buildinggadgets:items/` -> `buildinggadgets2:item/`,
   `buildinggadgets:block/` -> `buildinggadgets2:block/`, `buildinggadgets:item/` -> `buildinggadgets2:item/`).

4. Macaws-Suite-26.4.jar (mcwdoors):
   - Adds missing parent models `assets/mcwdoors/models/block/parent/fixed/stable_bottom.json` and
     `stable_bottom_rh.json` (mirrored from existing `stable_bottom_closed[_rh].json`, fixing 26
     `*_stable_head_door_bot[_rh].json` models).
   - Adds the 4 missing `assets/mcwdoors/models/block/waffle/cherry_waffle_door_{bot,bot_rh,top,top_rh}.json`
     block models referenced by `assets/mcwdoors/blockstates/cherry_waffle_door.json`.

5. FarmersDelight-Suite-26.4.jar:
   - Adds missing `assets/cratedelight/models/block/blueberry_crate.json` (using existing crate textures).
   - Adds missing `assets/storagedelight/models/block/oak_pantry_cabinet_open.json` (matching the 16x32
     `oak_pantry_cabinet.json` model).
   - Adds missing `assets/culturaldelights/models/block/white_eggplants_stage{0..5}.json` crop models
     (using existing `culturaldelights:block/eggplants_stage{0..5}` textures).

Note: `Supplementaries-Suite-26.4.jar` (`moonlight` `ForgeConfigHolder.<clinit>`) was verified at runtime
against NeoForge 26.4 (`ModConfig.setConfig(LoadedConfig, Function)`, `LoadedConfig(CommentedConfig, Path, ModConfig)`,
`LoadedConfig.path()`, `ConfigTracker.loadConfig(ModConfig, Path, Function)`) and already passes cleanly;
no patch is needed for `Supplementaries-Suite-26.4.jar`.

Uses ClassWriter.COMPUTE_MAXS only (no COMPUTE_FRAMES / EXPAND_FRAMES).
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, and ZIP_STORED for Jar-in-Jar.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

LETSDO_CLASS = "net/satisfy/farm_and_charm/core/util/GeneralUtil$GrowthSpeedUtil.class"
SFM_CLASS = "ca/teamdman/sfm/common/config/SFMConfigReadWriter.class"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CarpetP1Patcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String LETSDO_REL = "net/satisfy/farm_and_charm/core/util/GeneralUtil$GrowthSpeedUtil.class";
    static final String SFM_REL = "ca/teamdman/sfm/common/config/SFMConfigReadWriter.class";
    static final String SFM_OWNER = "ca/teamdman/sfm/common/config/SFMConfigReadWriter";
    static final String UPDATE_ACTIVE_DESC =
            "(Lnet/neoforged/fml/config/ModConfig;Ljava/nio/file/Path;Ljava/nio/file/Path;"
            + "Lcom/electronwill/nightconfig/core/CommentedConfig;)Z";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21CarpetP1Patcher <letsdo|sfm> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        String mode = args[1];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[2]);
        Path outDir = Paths.get(args[3]);
        int rc;
        if ("letsdo".equals(target)) {
            rc = patchLetsDo(inDir, outDir, apply);
        } else if ("sfm".equals(target)) {
            rc = patchSfm(inDir, outDir, apply);
        } else {
            System.err.println("Unknown target: " + target);
            rc = RC_PRECOND_FAIL;
        }
        System.exit(rc);
    }

    static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            return null;
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path out = outDir.resolve(rel);
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static int patchLetsDo(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, LETSDO_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(cn, "init", "()V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: GrowthSpeedUtil.init()V missing");
            return RC_PRECOND_FAIL;
        }
        Type blockStateType = Type.getObjectType("net/minecraft/world/level/block/state/BlockState");
        Type levelReaderType = Type.getObjectType("net/minecraft/world/level/LevelReader");
        Type blockGetterType = Type.getObjectType("net/minecraft/world/level/BlockGetter");

        LdcInsnNode targetLdc = null;
        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && blockStateType.equals(ldc.cst)) {
                // Pattern: LDC BlockState; AASTORE; DUP; ICONST_1; LDC <LevelReader|BlockGetter>; AASTORE
                AbstractInsnNode n1 = nextReal(ldc);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 != null && n1.getOpcode() == Opcodes.AASTORE
                        && n2 != null && n2.getOpcode() == Opcodes.DUP
                        && n3 != null && n3.getOpcode() == Opcodes.ICONST_1
                        && n4 instanceof LdcInsnNode ldc2) {
                    if (levelReaderType.equals(ldc2.cst)) {
                        unpatched++;
                        targetLdc = ldc2;
                    } else if (blockGetterType.equals(ldc2.cst)) {
                        patched++;
                    }
                }
            }
        }
        if (patched == 1 && unpatched == 0) {
            return RC_OK;
        }
        if (unpatched != 1 || patched != 0) {
            System.err.println("PRECOND_FAIL: GrowthSpeedUtil.init unexpected matches unpatched="
                    + unpatched + " patched=" + patched);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;
        targetLdc.cst = blockGetterType;
        writeClass(outDir, LETSDO_REL, cn);
        return RC_OK;
    }

    static int patchSfm(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, SFM_REL);
        if (cn == null) return RC_PRECOND_FAIL;

        MethodNode getBase = findMethod(cn, "getConfigBasePath", "()Ljava/nio/file/Path;");
        MethodNode setData = findMethod(cn, "setConfigData",
                "(Lnet/neoforged/fml/config/ModConfig;Lcom/electronwill/nightconfig/core/CommentedConfig;)Z");
        MethodNode updateActive = findMethod(cn, "updateActiveConfigAndFireReloadedEvent", UPDATE_ACTIVE_DESC);
        if (getBase == null || setData == null || updateActive == null) {
            System.err.println("PRECOND_FAIL: SFMConfigReadWriter expected methods missing");
            return RC_PRECOND_FAIL;
        }

        // 1. Check getConfigBasePath: "getServerConfigPath" -> "getSyncedConfigPath"
        LdcInsnNode baseLdc = null;
        int baseUnpatched = 0;
        int basePatched = 0;
        for (AbstractInsnNode n = getBase.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("getServerConfigPath".equals(ldc.cst)) {
                    baseUnpatched++;
                    baseLdc = ldc;
                } else if ("getSyncedConfigPath".equals(ldc.cst)) {
                    basePatched++;
                }
            }
        }
        if (!((basePatched == 1 && baseUnpatched == 0) || (baseUnpatched == 1 && basePatched == 0))) {
            System.err.println("PRECOND_FAIL: SFM getConfigBasePath unexpected matches unpatched="
                    + baseUnpatched + " patched=" + basePatched);
            return RC_PRECOND_FAIL;
        }

        // 2. Check setConfigData: legacy reflection vs redirected to updateActiveConfigAndFireReloadedEvent
        boolean setDataLegacy = false;
        boolean setDataPatched = false;
        for (AbstractInsnNode n = setData.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "setConfigData".equals(ldc.cst)) {
                setDataLegacy = true;
            }
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && SFM_OWNER.equals(mi.owner)
                    && "updateActiveConfigAndFireReloadedEvent".equals(mi.name)
                    && UPDATE_ACTIVE_DESC.equals(mi.desc)) {
                setDataPatched = true;
            }
        }
        if (setDataLegacy == setDataPatched) {
            System.err.println("PRECOND_FAIL: SFM setConfigData unexpected state legacy="
                    + setDataLegacy + " patched=" + setDataPatched);
            return RC_PRECOND_FAIL;
        }

        boolean needs = (baseUnpatched == 1) || setDataLegacy;
        if (!needs) return RC_OK;
        if (!apply) return RC_NEEDS_PATCH;

        if (baseUnpatched == 1) {
            baseLdc.cst = "getSyncedConfigPath";
        }
        if (setDataLegacy) {
            setData.instructions.clear();
            setData.tryCatchBlocks.clear();
            setData.localVariables = null;
            setData.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setData.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            setData.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            setData.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            setData.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, SFM_OWNER, "updateActiveConfigAndFireReloadedEvent", UPDATE_ACTIVE_DESC, false));
            setData.instructions.add(new InsnNode(Opcodes.IRETURN));
        }

        writeClass(outDir, SFM_REL, cn);
        return RC_OK;
    }
}
'''


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    search_roots: list[pathlib.Path] = []
    if asm_dir is not None:
        search_roots.append(asm_dir)
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        search_roots.append(pathlib.Path(env_dir))
    search_roots.append(pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    search_roots.append(pathlib.Path.home() / ".gradle" / "caches")
    search_roots.append(pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    found: dict[str, list[pathlib.Path]] = {"asm": [], "asm-tree": []}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*-9.*.jar"):
            name = p.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            if name.startswith("asm-9."):
                found["asm"].append(p)
            elif name.startswith("asm-tree-9."):
                found["asm-tree"].append(p)
        if found["asm"] and found["asm-tree"]:
            break
    if not found["asm"] or not found["asm-tree"]:
        raise FileNotFoundError(
            "Could not locate OW2 ASM 9.x jars (asm-9.*.jar and asm-tree-9.*.jar). Pass --asm-dir or set OALGO_ASM_DIR."
        )
    return [sorted(found["asm"])[-1], sorted(found["asm-tree"])[-1]]


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[pathlib.Path]) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    src = work_dir / "V21CarpetP1Patcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(["javac", "-cp", cp, "-d", str(work_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed rc={res.returncode}")
    return work_dir


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def repack_jar(
    in_jar: pathlib.Path,
    out_jar: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    if not replacements and not additions and out_jar.resolve() == in_jar.resolve():
        print(f"[noop] already patched: {out_jar} sha256={sha256_file(out_jar)}")
        return
    out_jar.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="carpet_p1_repack_") as td:
        stage = pathlib.Path(td) / "repacked.jar"
        with zipfile.ZipFile(in_jar, "r") as zin, zipfile.ZipFile(stage, "w") as zout:
            entries: dict[str, tuple[bytes, int, int]] = {}
            for info in zin.infolist():
                if info.filename.startswith("META-INF/") and info.filename.endswith((".SF", ".DSA", ".RSA", ".EC")):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                comp = zipfile.ZIP_STORED if (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ) else info.compress_type
                entries[info.filename] = (data, comp, info.external_attr)
            for fname, data in additions.items():
                entries[fname] = (data, zipfile.ZIP_DEFLATED, 0o644 << 16)
            for fname in sorted(entries):
                data, comp, ext_attr = entries[fname]
                zi = zipfile.ZipInfo(filename=fname, date_time=ZIP_DT)
                zi.compress_type = comp
                zi.external_attr = ext_attr
                zout.writestr(zi, data)
        shutil.move(str(stage), str(out_jar))
    print(
        f"[patched] {out_jar} ({out_jar.stat().st_size:,} B) "
        f"replaced={len(replacements)} added={len(additions)} sha256={sha256_file(out_jar)}"
    )


def patch_bytecode_jar(
    target_key: str,
    rel_class: str,
    in_jar: pathlib.Path,
    out_jar: pathlib.Path,
    check_only: bool,
    asm_jars: list[pathlib.Path],
) -> int:
    if not in_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {in_jar}\n")
        return 2
    with tempfile.TemporaryDirectory(prefix=f"carpet_p1_{target_key}_") as tmp:
        td = pathlib.Path(tmp)
        in_dir = td / "in"
        out_dir = td / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(in_jar, "r") as zin:
            if rel_class not in set(zin.namelist()):
                sys.stderr.write(f"PRECOND_FAIL: missing {rel_class} in {in_jar}\n")
                return 2
            dst = in_dir / rel_class
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zin.read(rel_class))
        cls_dir = compile_java_patcher(td / "cls", asm_jars)
        cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            ["java", "-cp", cp, "V21CarpetP1Patcher", target_key, mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if check_only or res.returncode != 0:
            return res.returncode
        patched_file = out_dir / rel_class
        replacements = {rel_class: patched_file.read_bytes()} if patched_file.is_file() else {}
        repack_jar(in_jar, out_jar, replacements, {})
        return 0


def patch_bg2(in_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool) -> int:
    if not in_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {in_jar}\n")
        return 2
    with zipfile.ZipFile(in_jar, "r") as zin:
        names = set(zin.namelist())
        if "assets/buildinggadgets2/textures/block/construction_block.png" not in names or \
                "assets/buildinggadgets2/textures/block/render_block.png" not in names:
            sys.stderr.write(f"PRECOND_FAIL: expected buildinggadgets2 textures missing in {in_jar}\n")
            return 2
        replacements: dict[str, bytes] = {}
        for name in sorted(names):
            if not (name.startswith("assets/buildinggadgets2/") and name.endswith(".json")):
                continue
            if "/blockstates/" not in name and "/models/" not in name and "/items/" not in name:
                continue
            raw = zin.read(name).decode("utf-8")
            if "buildinggadgets:" not in raw:
                continue
            updated = (
                raw.replace("buildinggadgets:blocks/effect_block", "buildinggadgets2:block/render_block")
                .replace("buildinggadgets:blocks/", "buildinggadgets2:block/")
                .replace("buildinggadgets:items/", "buildinggadgets2:item/")
                .replace("buildinggadgets:block/", "buildinggadgets2:block/")
                .replace("buildinggadgets:item/", "buildinggadgets2:item/")
            )
            if "buildinggadgets:" in updated:
                sys.stderr.write(f"PRECOND_FAIL: unresolved legacy ref in {name}\n")
                return 2
            # Validate JSON parses cleanly
            json.loads(updated)
            if updated != raw:
                replacements[name] = updated.encode("utf-8")

    if check_only:
        return 1 if replacements else 0
    repack_jar(in_jar, out_jar, replacements, {})
    return 0


def patch_macaws(in_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool) -> int:
    if not in_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {in_jar}\n")
        return 2
    with zipfile.ZipFile(in_jar, "r") as zin:
        names = set(zin.namelist())
        req_sources = (
            "assets/mcwdoors/models/block/parent/fixed/stable_bottom_closed.json",
            "assets/mcwdoors/models/block/parent/fixed/stable_bottom_closed_rh.json",
            "assets/mcwdoors/blockstates/cherry_waffle_door.json",
            "assets/mcwdoors/textures/block/cherry_four_panel_door_lower.png",
            "assets/mcwdoors/textures/block/cherry_four_panel_door_upper.png",
        )
        for req in req_sources:
            if req not in names:
                sys.stderr.write(f"PRECOND_FAIL: missing {req} in {in_jar}\n")
                return 2

        desired_additions: dict[str, bytes] = {
            "assets/mcwdoors/models/block/parent/fixed/stable_bottom.json": zin.read(
                "assets/mcwdoors/models/block/parent/fixed/stable_bottom_closed.json"
            ),
            "assets/mcwdoors/models/block/parent/fixed/stable_bottom_rh.json": zin.read(
                "assets/mcwdoors/models/block/parent/fixed/stable_bottom_closed_rh.json"
            ),
        }
        cherry_specs = {
            "cherry_waffle_door_bot.json": "mcwdoors:block/parent/core/door_bottom",
            "cherry_waffle_door_bot_rh.json": "mcwdoors:block/parent/core/door_bottom_rh",
            "cherry_waffle_door_top.json": "mcwdoors:block/parent/core/door_top",
            "cherry_waffle_door_top_rh.json": "mcwdoors:block/parent/core/door_top_rh",
        }
        for fname, parent in cherry_specs.items():
            payload = {
                "parent": parent,
                "textures": {
                    "bottom": "mcwdoors:block/cherry_four_panel_door_lower",
                    "particle": "mcwdoors:block/cherry_four_panel_door_lower",
                    "top": "mcwdoors:block/cherry_four_panel_door_upper",
                },
            }
            desired_additions[f"assets/mcwdoors/models/block/waffle/{fname}"] = (
                json.dumps(payload, indent=2) + "\n"
            ).encode("utf-8")

        additions = {k: v for k, v in desired_additions.items() if k not in names or zin.read(k) != v}

    if check_only:
        return 1 if additions else 0
    repack_jar(in_jar, out_jar, {}, additions)
    return 0


def patch_farmersdelight(in_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool) -> int:
    if not in_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {in_jar}\n")
        return 2
    with zipfile.ZipFile(in_jar, "r") as zin:
        names = set(zin.namelist())
        req_sources = (
            "assets/cratedelight/blockstates/blueberry_crate.json",
            "assets/cratedelight/textures/block/blueberry_crate_side.png",
            "assets/cratedelight/textures/block/blueberry_crate_top.png",
            "assets/cratedelight/textures/block/crate_bottom.png",
            "assets/storagedelight/blockstates/oak_pantry_cabinet.json",
            "assets/storagedelight/models/block/oak_pantry_cabinet.json",
            "assets/culturaldelights/blockstates/white_eggplants.json",
        ) + tuple(f"assets/culturaldelights/textures/block/eggplants_stage{i}.png" for i in range(6))
        for req in req_sources:
            if req not in names:
                sys.stderr.write(f"PRECOND_FAIL: missing {req} in {in_jar}\n")
                return 2

        desired_additions: dict[str, bytes] = {}
        blueberry_model = {
            "parent": "minecraft:block/cube_bottom_top",
            "textures": {
                "bottom": "cratedelight:block/crate_bottom",
                "side": "cratedelight:block/blueberry_crate_side",
                "top": "cratedelight:block/blueberry_crate_top",
            },
        }
        desired_additions["assets/cratedelight/models/block/blueberry_crate.json"] = (
            json.dumps(blueberry_model, indent=2) + "\n"
        ).encode("utf-8")
        desired_additions["assets/storagedelight/models/block/oak_pantry_cabinet_open.json"] = zin.read(
            "assets/storagedelight/models/block/oak_pantry_cabinet.json"
        )
        for i in range(6):
            stage_model = {
                "parent": "minecraft:block/crop",
                "render_type": "minecraft:cutout",
                "textures": {
                    "crop": f"culturaldelights:block/eggplants_stage{i}",
                },
            }
            desired_additions[f"assets/culturaldelights/models/block/white_eggplants_stage{i}.json"] = (
                json.dumps(stage_model, indent=2) + "\n"
            ).encode("utf-8")

        additions = {k: v for k, v in desired_additions.items() if k not in names or zin.read(k) != v}

    if check_only:
        return 1 if additions else 0
    repack_jar(in_jar, out_jar, {}, additions)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave-2 P1 carpet patcher for v1.0.21 (5 JARs).")
    parser.add_argument(
        "target",
        choices=("letsdo", "sfm", "bg2", "macaws", "farmersdelight"),
        help="Target mod/suite to check or patch",
    )
    parser.add_argument("jar", type=pathlib.Path, help="Input JAR path")
    parser.add_argument("--output", "-o", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched, 2 on precondition fail")
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    out_jar = args.output if args.output is not None else args.jar
    if args.target in ("letsdo", "sfm"):
        try:
            asm_jars = find_asm_jars(args.asm_dir)
        except FileNotFoundError as exc:
            sys.stderr.write(f"PRECOND_FAIL: {exc}\n")
            return 2
        rel = LETSDO_CLASS if args.target == "letsdo" else SFM_CLASS
        return patch_bytecode_jar(args.target, rel, args.jar, out_jar, args.check, asm_jars)
    if args.target == "bg2":
        return patch_bg2(args.jar, out_jar, args.check)
    if args.target == "macaws":
        return patch_macaws(args.jar, out_jar, args.check)
    return patch_farmersdelight(args.jar, out_jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
