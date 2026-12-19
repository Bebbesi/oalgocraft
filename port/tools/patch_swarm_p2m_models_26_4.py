#!/usr/bin/env python3
"""Swarm Goal Wave G2D (#476 / #475 / #446) asset, model, GeckoLib, and
Supplementaries spectator-guard patcher for MC 26.4 / NeoForge 26.4.0.32-beta.

Deterministic, idempotent --apply / --check patcher. JSON/asset edits run
directly in Python; Supplementaries bytecode edits use OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frame) verified with
CheckClassAdapter(..., true). Rewritten jars use ZIP_DEFLATED level 6 while
preserving existing ZIP_STORED entries (exact file_size, CRC32, compress_type),
verified with full testzip(), nested META-INF/jarjar/*.jar testzip(), duplicate
and metadata checks, and 8x retry atomic replace.

Owned jars (14):
  1. Macaws-Suite-26.4.jar
     - Delete orphan assets/mcwwindows/items/window_bar.json and
       assets/mcwwindows/models/item/window_bar.json (0 class/lang/data refs).
  2. buzzier_bees-26.4-7.0.1.jar
     - Delete orphan assets/buzzier_bees/items/glazed_ham.json and
       assets/buzzier_bees/models/item/glazed_ham.json (0 class/lang/data refs).
  3. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar
     - Add textures.particle (fluxnetworks:block/flux_plug_on / flux_point_on)
       to assets/fluxnetworks/models/block/flux_{plug,point}_inventory.json.
  4. create_connected-1.3.4-mc1.21.1.jar
     - Add "parent": "create_connected:block/kinetic_battery/item" to
       assets/create_connected/models/item/kinetic_battery.json.
  5. ars_nouveau-26.4-5.14.0.jar
     - Add textures.particle (ars_nouveau:block/fire_0) to
       assets/ars_nouveau/models/item/magic_fire.json.
     - Add assets/ars_nouveau/items/planarium_projector.json referencing
       ars_nouveau:block/planarium_block.
  6. malum-26.4-1.8.2.jar
     - Add textures.particle (malum:item/soul_of_{a_scythe,the_anchor}) to
       assets/malum/models/item/soul_of_{a_scythe,the_anchor}.json.
  7. atmospheric-26.4-7.1.1.jar
     - Add textures.particle (atmospheric:item/tetra_bucket/beacon) to
       assets/atmospheric/models/item/tetra_bucket.json.
  8. environmental-26.4-5.1.0.jar
     - Add textures.particle (environmental:item/koi_bucket/kohaku) to
       assets/environmental/models/item/koi_bucket.json.
     - Add textures.particle (environmental:item/slabfish_bucket/aspen) to
       assets/environmental/models/item/slabfish_bucket.json.
  9. upgrade_aquatic-26.4-7.0.4.jar
     - Add textures.particle (upgrade_aquatic:item/pike_bucket/amur) to
       assets/upgrade_aquatic/models/item/pike_bucket.json.
 10. FarmersDelight-26.4-1.3.0.jar
     - Add assets/farmersdelight/items/copper_knife.json referencing
       delightful:item/copper_knife.
 11. delightful-neoforge-26.4-3.8.1.jar
     - Add 8 assets/delightful/items/debug_<base>.json definitions referencing
       existing delightful:item/<base>_slice models.
 12. ExtremeReactors2-26.4-2.4.28.jar
     - Add assets/bigreactors/items/energizerstatus.json referencing
       bigreactors:block/energizer/casing_00_single.
 13. ntgl-26.4-3.1.8.jar
     - Update "format_version": "1.21.110" -> "1.21.20" across all 8 weapon
       geo files (classic10mm, deathclaw_gauntlet, pistol10mm, revolver; both
       assets/ntgl/geckolib/models/geo/weapons/*.geo.json.json and
       assets/ntgl/geo/weapons/*.geo.json).
 14. supplementaries-26.1.2-4.0.3-neoforge.jar
     - Prepend `if (inv.player.isSpectator()) return null;` to
       createMenu(int, Inventory) in NoticeBoardBlockTile and LunchBoxBlockTile
       (matching CannonBlockTile, SafeBlockTile, and SackBlockTile).

Usage:
  python -B port/tools/patch_swarm_p2m_models_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p2m_models_26_4.py --apply [mods_dir] [--asm-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

MACAWS_JAR = "Macaws-Suite-26.4.jar"
BUZZIER_JAR = "buzzier_bees-26.4-7.0.1.jar"
FLUX_JAR = "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"
CREATE_CONN_JAR = "create_connected-1.3.4-mc1.21.1.jar"
ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
MALUM_JAR = "malum-26.4-1.8.2.jar"
ATMOSPHERIC_JAR = "atmospheric-26.4-7.1.1.jar"
ENVIRONMENTAL_JAR = "environmental-26.4-5.1.0.jar"
UPGRADE_AQUATIC_JAR = "upgrade_aquatic-26.4-7.0.4.jar"
FARMERS_DELIGHT_JAR = "FarmersDelight-26.4-1.3.0.jar"
DELIGHTFUL_JAR = "delightful-neoforge-26.4-3.8.1.jar"
EXTREME_REACTORS_JAR = "ExtremeReactors2-26.4-2.4.28.jar"
NTGL_JAR = "ntgl-26.4-3.1.8.jar"
SUPP_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar"

OWNED_JARS = frozenset(
    {
        MACAWS_JAR,
        BUZZIER_JAR,
        FLUX_JAR,
        CREATE_CONN_JAR,
        ARS_JAR,
        MALUM_JAR,
        ATMOSPHERIC_JAR,
        ENVIRONMENTAL_JAR,
        UPGRADE_AQUATIC_JAR,
        FARMERS_DELIGHT_JAR,
        DELIGHTFUL_JAR,
        EXTREME_REACTORS_JAR,
        NTGL_JAR,
        SUPP_JAR,
    }
)

# (jar_name, entry_path) to delete
ORPHAN_DELETIONS: tuple[tuple[str, str], ...] = (
    (MACAWS_JAR, "assets/mcwwindows/items/window_bar.json"),
    (MACAWS_JAR, "assets/mcwwindows/models/item/window_bar.json"),
    (BUZZIER_JAR, "assets/buzzier_bees/items/glazed_ham.json"),
    (BUZZIER_JAR, "assets/buzzier_bees/models/item/glazed_ham.json"),
)

# (jar_name, model_entry_path, particle_sprite_id, expected_png_entry)
PARTICLE_ADDITIONS: tuple[tuple[str, str, str, str], ...] = (
    (
        FLUX_JAR,
        "assets/fluxnetworks/models/block/flux_plug_inventory.json",
        "fluxnetworks:block/flux_plug_on",
        "assets/fluxnetworks/textures/block/flux_plug_on.png",
    ),
    (
        FLUX_JAR,
        "assets/fluxnetworks/models/block/flux_point_inventory.json",
        "fluxnetworks:block/flux_point_on",
        "assets/fluxnetworks/textures/block/flux_point_on.png",
    ),
    (
        ARS_JAR,
        "assets/ars_nouveau/models/item/magic_fire.json",
        "ars_nouveau:block/fire_0",
        "assets/ars_nouveau/textures/block/fire_0.png",
    ),
    (
        MALUM_JAR,
        "assets/malum/models/item/soul_of_a_scythe.json",
        "malum:item/soul_of_a_scythe",
        "assets/malum/textures/item/soul_of_a_scythe.png",
    ),
    (
        MALUM_JAR,
        "assets/malum/models/item/soul_of_the_anchor.json",
        "malum:item/soul_of_the_anchor",
        "assets/malum/textures/item/soul_of_the_anchor.png",
    ),
    (
        ATMOSPHERIC_JAR,
        "assets/atmospheric/models/item/tetra_bucket.json",
        "atmospheric:item/tetra_bucket/beacon",
        "assets/atmospheric/textures/item/tetra_bucket/beacon.png",
    ),
    (
        ENVIRONMENTAL_JAR,
        "assets/environmental/models/item/koi_bucket.json",
        "environmental:item/koi_bucket/kohaku",
        "assets/environmental/textures/item/koi_bucket/kohaku.png",
    ),
    (
        ENVIRONMENTAL_JAR,
        "assets/environmental/models/item/slabfish_bucket.json",
        "environmental:item/slabfish_bucket/aspen",
        "assets/environmental/textures/item/slabfish_bucket/aspen.png",
    ),
    (
        UPGRADE_AQUATIC_JAR,
        "assets/upgrade_aquatic/models/item/pike_bucket.json",
        "upgrade_aquatic:item/pike_bucket/amur",
        "assets/upgrade_aquatic/textures/item/pike_bucket/amur.png",
    ),
)

# (jar_name, model_entry_path, parent_model_id, expected_parent_json_entry)
PARENT_ADDITIONS: tuple[tuple[str, str, str, str], ...] = (
    (
        CREATE_CONN_JAR,
        "assets/create_connected/models/item/kinetic_battery.json",
        "create_connected:block/kinetic_battery/item",
        "assets/create_connected/models/block/kinetic_battery/item.json",
    ),
)

DELIGHTFUL_DEBUG_BASES: tuple[str, ...] = (
    "gloomgourd_pie",
    "blueberry_pie",
    "green_apple_pie",
    "chorus_pie",
    "mulberry_pie",
    "passion_fruit_tart",
    "mutton_pie",
    "source_berry_pie",
)

# (jar_name, items_entry_path, target_model_id, target_model_jar, target_model_entry)
ITEM_DEF_ADDITIONS: tuple[tuple[str, str, str, str, str], ...] = (
    (
        FARMERS_DELIGHT_JAR,
        "assets/farmersdelight/items/copper_knife.json",
        "delightful:item/copper_knife",
        DELIGHTFUL_JAR,
        "assets/delightful/models/item/copper_knife.json",
    ),
    (
        ARS_JAR,
        "assets/ars_nouveau/items/planarium_projector.json",
        "ars_nouveau:block/planarium_block",
        ARS_JAR,
        "assets/ars_nouveau/models/block/planarium_block.json",
    ),
    (
        EXTREME_REACTORS_JAR,
        "assets/bigreactors/items/energizerstatus.json",
        "bigreactors:block/energizer/casing_00_single",
        EXTREME_REACTORS_JAR,
        "assets/bigreactors/models/block/energizer/casing_00_single.json",
    ),
    *(
        (
            DELIGHTFUL_JAR,
            f"assets/delightful/items/debug_{base}.json",
            f"delightful:item/{base}_slice",
            DELIGHTFUL_JAR,
            f"assets/delightful/models/item/{base}_slice.json",
        )
        for base in DELIGHTFUL_DEBUG_BASES
    ),
)

NTGL_GEO_WEAPONS: tuple[str, ...] = (
    "classic10mm",
    "deathclaw_gauntlet",
    "pistol10mm",
    "revolver",
)

NTGL_GEO_ENTRIES: tuple[str, ...] = (
    *(f"assets/ntgl/geckolib/models/geo/weapons/{w}.geo.json.json" for w in NTGL_GEO_WEAPONS),
    *(f"assets/ntgl/geo/weapons/{w}.geo.json" for w in NTGL_GEO_WEAPONS),
)

GEO_VERSION_RE = re.compile(r'("format_version"\s*:\s*")1\.21\.110(")')
GEO_TARGET_VERSION = "1.21.20"

ASM_TARGETS: tuple[tuple[str, str, str], ...] = (
    (
        "notice_board",
        SUPP_JAR,
        "net/mehvahdjukaar/supplementaries/common/block/tiles/NoticeBoardBlockTile.class",
    ),
    (
        "lunch_box",
        SUPP_JAR,
        "net/mehvahdjukaar/supplementaries/common/block/tiles/LunchBoxBlockTile.class",
    ),
)

FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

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
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP2mModelsAsmPatcher {
    private static final String INV = "net/minecraft/world/entity/player/Inventory";
    private static final String INV_DESC = "L" + INV + ";";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String PLAYER_DESC = "L" + PLAYER + ";";
    private static final String MENU_DESC = "Lnet/minecraft/world/inventory/AbstractContainerMenu;";
    private static final String CREATE_MENU_DESC = "(I" + INV_DESC + ")" + MENU_DESC;

    private static final String NOTICE_BOARD =
        "net/mehvahdjukaar/supplementaries/common/block/tiles/NoticeBoardBlockTile";
    private static final String NOTICE_BOARD_MENU =
        "net/mehvahdjukaar/supplementaries/common/inventories/NoticeBoardContainerMenu";
    private static final String LUNCH_BOX =
        "net/mehvahdjukaar/supplementaries/common/block/tiles/LunchBoxBlockTile";
    private static final String VAR_SIZE_MENU =
        "net/mehvahdjukaar/supplementaries/common/inventories/VariableSizeContainerMenu";

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2mModelsAsmPatcher (--check|--apply) (<key> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        for (int i = 1; i < args.length; i += 2) {
            String key = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] raw = Files.readAllBytes(clsPath);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            String expectedOwner;
            String expectedMenu;
            if ("notice_board".equals(key)) {
                expectedOwner = NOTICE_BOARD;
                expectedMenu = NOTICE_BOARD_MENU;
            } else if ("lunch_box".equals(key)) {
                expectedOwner = LUNCH_BOX;
                expectedMenu = VAR_SIZE_MENU;
            } else {
                throw new IllegalArgumentException("Unknown target key: " + key);
            }

            if (!expectedOwner.equals(cn.name)) {
                throw new IllegalStateException("Expected class " + expectedOwner + ", got " + cn.name);
            }

            int pending = patchCreateMenu(cn, expectedMenu, apply);
            if (pending == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + pending);
            } else {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                byte[] out = cw.toByteArray();
                Files.write(clsPath, out);
                System.out.println("PATCHED|" + key + "|" + pending);
            }
        }
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn, int limit) {
        List<AbstractInsnNode> out = new ArrayList<>(limit);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null && out.size() < limit; n = n.getNext()) {
            int t = n.getType();
            if (t != AbstractInsnNode.LABEL && t != AbstractInsnNode.LINE && t != AbstractInsnNode.FRAME) {
                out.add(n);
            }
        }
        return out;
    }

    private static boolean hasSpectatorGuard(List<AbstractInsnNode> insns) {
        if (insns.size() < 6) {
            return false;
        }
        if (!(insns.get(0) instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 2) {
            return false;
        }
        if (!(insns.get(1) instanceof FieldInsnNode f1)
            || f1.getOpcode() != Opcodes.GETFIELD
            || !INV.equals(f1.owner)
            || !"player".equals(f1.name)
            || !PLAYER_DESC.equals(f1.desc)) {
            return false;
        }
        if (!(insns.get(2) instanceof MethodInsnNode m2)
            || m2.getOpcode() != Opcodes.INVOKEVIRTUAL
            || !PLAYER.equals(m2.owner)
            || !"isSpectator".equals(m2.name)
            || !"()Z".equals(m2.desc)) {
            return false;
        }
        if (!(insns.get(3) instanceof JumpInsnNode j3) || j3.getOpcode() != Opcodes.IFEQ) {
            return false;
        }
        return insns.get(4).getOpcode() == Opcodes.ACONST_NULL
            && insns.get(5).getOpcode() == Opcodes.ARETURN;
    }

    private static int patchCreateMenu(ClassNode cn, String expectedMenu, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("createMenu".equals(mn.name) && CREATE_MENU_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException(cn.name + ": missing createMenu" + CREATE_MENU_DESC);
        }
        if ((target.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
            throw new IllegalStateException(cn.name + ".createMenu: unexpected access flags " + target.access);
        }
        List<AbstractInsnNode> head = realInsns(target, 7);
        if (hasSpectatorGuard(head)) {
            return 0;
        }
        if (head.isEmpty()
            || !(head.get(0) instanceof TypeInsnNode t0)
            || t0.getOpcode() != Opcodes.NEW
            || !expectedMenu.equals(t0.desc)) {
            throw new IllegalStateException(
                cn.name + ".createMenu: unexpected first instruction "
                    + (head.isEmpty() ? "<empty>" : head.get(0).getClass().getSimpleName() + ":" + head.get(0).getOpcode())
            );
        }
        if (!apply) {
            return 1;
        }
        AbstractInsnNode firstReal = head.get(0);
        LabelNode lContinue = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, INV, "player", PLAYER_DESC));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        guard.add(new InsnNode(Opcodes.ACONST_NULL));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lContinue);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            3, new Object[] { cn.name, Opcodes.INTEGER, INV },
            0, new Object[0]
        ));
        target.instructions.insertBefore(firstReal, guard);
        return 1;
    }
}
"""


def _default_java() -> Path:
    env = os.environ.get("OALGO_JAVA_EXE")
    if env:
        return Path(env)
    exe = "java.exe" if os.name == "nt" else "java"
    bundled = CLIENT_DIR / "runtime" / "java-25" / "bin" / exe
    if bundled.is_file():
        return bundled
    found = shutil.which("java")
    return Path(found) if found else bundled


def _default_javac() -> Path:
    env = os.environ.get("OALGO_JAVAC_EXE")
    if env:
        return Path(env)
    exe = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2*"), reverse=True))
    for home in homes:
        cand = home / "bin" / exe
        if cand.is_file():
            return cand
    found = shutil.which("javac")
    return Path(found) if found else Path(exe)


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2mModelsAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _format_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _item_model_def(model_id: str) -> dict[str, Any]:
    return {"model": {"type": "minecraft:model", "model": model_id}}


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, payload: bytes, modified: bool) -> None:
    zinfo = zipfile.ZipInfo(
        filename=zi.filename,
        date_time=FIXED_ZIP_TIME if modified else zi.date_time,
    )
    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
    zinfo.compress_type = ctype
    zinfo.external_attr = zi.external_attr
    if not modified:
        zinfo.comment = zi.comment
        zinfo.extra = zi.extra
    if ctype == zipfile.ZIP_STORED:
        zinfo.file_size = len(payload)
        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
        zout.writestr(zinfo, payload)
    else:
        zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)


def rewrite_outer_jar(
    jar_path: Path,
    updates: dict[str, bytes],
    additions: dict[str, bytes],
    deletions: set[str],
) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    overlap = (set(updates) & set(additions)) | (set(updates) & deletions) | (set(additions) & deletions)
    if overlap:
        raise RuntimeError(f"{jar_path.name}: overlapping edit sets {sorted(overlap)}")

    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen_upd: set[str] = set()
        seen_del: set[str] = set()
        expected_meta: dict[str, tuple[int, int, int]] = {}
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in deletions:
                    seen_del.add(name)
                    continue
                if name in additions:
                    raise RuntimeError(f"{jar_path.name}: addition already exists: {name}")
                if name in updates:
                    seen_upd.add(name)
                    payload = updates[name]
                    modified = True
                else:
                    payload = zin.read(name)
                    modified = False
                ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                expected_meta[name] = (len(payload), zlib.crc32(payload) & 0xFFFFFFFF, ctype)
                _write_entry(zout, zi, payload, modified=modified)

            for name in sorted(additions):
                payload = additions[name]
                zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                zinfo.external_attr = 0o100644 << 16
                zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected_meta[name] = (len(payload), zlib.crc32(payload) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED)

        missing_upd = set(updates) - seen_upd
        if missing_upd:
            raise RuntimeError(f"{jar_path.name}: missing updated entries {sorted(missing_upd)}")
        missing_del = deletions - seen_del
        if missing_del:
            raise RuntimeError(f"{jar_path.name}: missing deleted entries {sorted(missing_del)}")

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"{jar_path.name}: corrupt entry after rewrite: {bad}")
            infos = zchk.infolist()
            if len(infos) != len({i.filename for i in infos}):
                raise RuntimeError(f"{jar_path.name}: duplicate entries after rewrite")
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise RuntimeError(f"{jar_path.name}: metadata mismatch for {info.filename}")
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    with zipfile.ZipFile(io.BytesIO(zchk.read(info.filename)), "r") as nz:
                        nbad = nz.testzip()
                        if nbad is not None:
                            raise RuntimeError(f"{jar_path.name}!{info.filename}: corrupt nested entry {nbad}")

        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    unique_jars = sorted(OWNED_JARS)
    missing_jars = [j for j in unique_jars if not (mods_dir / j).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 2

    jar_names_cache: dict[str, set[str]] = {}
    for j in unique_jars:
        with zipfile.ZipFile(mods_dir / j, "r") as zf:
            jar_names_cache[j] = set(zf.namelist())

    # Validate referenced textures/models exist in owned jars.
    for jar_name, _model_entry, _sprite, png_entry in PARTICLE_ADDITIONS:
        if png_entry not in jar_names_cache[jar_name]:
            raise RuntimeError(f"{jar_name}: expected particle texture missing: {png_entry}")
    for jar_name, _model_entry, _parent, parent_entry in PARENT_ADDITIONS:
        if parent_entry not in jar_names_cache[jar_name]:
            raise RuntimeError(f"{jar_name}: expected parent model missing: {parent_entry}")
    for _jar_name, _item_entry, _model_id, target_jar, target_entry in ITEM_DEF_ADDITIONS:
        if target_entry not in jar_names_cache[target_jar]:
            raise RuntimeError(f"{target_jar}: expected target model missing: {target_entry}")

    updates_by_jar: dict[str, dict[str, bytes]] = {}
    additions_by_jar: dict[str, dict[str, bytes]] = {}
    deletions_by_jar: dict[str, set[str]] = {}
    problems = 0
    patched_sites = 0
    total_checks = 0

    def report_ok(loc: str) -> None:
        nonlocal total_checks
        total_checks += 1
        print(f"[{'SKIP' if apply else 'OK':5s}] {loc}")

    def report_pending(loc: str, detail: str) -> None:
        nonlocal total_checks, problems, patched_sites
        total_checks += 1
        if apply:
            patched_sites += 1
            print(f"[PATCH] {loc} ({detail})")
        else:
            problems += 1
            print(f"[FAIL ] {loc} ({detail})")

    # 1. Orphan JSON deletions (4 entries across 2 jars)
    for jar_name, entry in ORPHAN_DELETIONS:
        loc = f"{jar_name} :: {entry}"
        if entry in jar_names_cache[jar_name]:
            report_pending(loc, "delete orphan")
            if apply:
                deletions_by_jar.setdefault(jar_name, set()).add(entry)
        else:
            report_ok(loc)

    # 2. Particle additions (9 models across 7 jars)
    for jar_name, entry, sprite_id, _png in PARTICLE_ADDITIONS:
        loc = f"{jar_name} :: {entry}"
        if entry not in jar_names_cache[jar_name]:
            raise RuntimeError(f"{jar_name}: missing model {entry}")
        with zipfile.ZipFile(mods_dir / jar_name, "r") as zf:
            data = json.loads(zf.read(entry).decode("utf-8"))
        if not isinstance(data, dict):
            raise RuntimeError(f"{loc}: expected JSON object")
        textures = data.get("textures")
        if isinstance(textures, dict) and textures.get("particle") == sprite_id:
            report_ok(loc)
        else:
            report_pending(loc, f"set textures.particle={sprite_id}")
            if apply:
                if textures is None:
                    textures = {}
                    data["textures"] = textures
                elif not isinstance(textures, dict):
                    raise RuntimeError(f"{loc}: textures is not an object")
                textures["particle"] = sprite_id
                updates_by_jar.setdefault(jar_name, {})[entry] = _format_json(data)

    # 3. Parent additions (1 model: create_connected kinetic_battery)
    for jar_name, entry, parent_id, _parent_entry in PARENT_ADDITIONS:
        loc = f"{jar_name} :: {entry}"
        if entry not in jar_names_cache[jar_name]:
            raise RuntimeError(f"{jar_name}: missing model {entry}")
        with zipfile.ZipFile(mods_dir / jar_name, "r") as zf:
            data = json.loads(zf.read(entry).decode("utf-8"))
        if not isinstance(data, dict):
            raise RuntimeError(f"{loc}: expected JSON object")
        if data.get("parent") == parent_id:
            report_ok(loc)
        else:
            report_pending(loc, f"set parent={parent_id}")
            if apply:
                ordered: dict[str, Any] = {"parent": parent_id}
                for k, v in data.items():
                    if k != "parent":
                        ordered[k] = v
                updates_by_jar.setdefault(jar_name, {})[entry] = _format_json(ordered)

    # 4. Missing item definitions (11 entries across 4 jars)
    for jar_name, entry, model_id, _tjar, _tentry in ITEM_DEF_ADDITIONS:
        loc = f"{jar_name} :: {entry}"
        expected_obj = _item_model_def(model_id)
        if entry in jar_names_cache[jar_name]:
            with zipfile.ZipFile(mods_dir / jar_name, "r") as zf:
                cur_obj = json.loads(zf.read(entry).decode("utf-8"))
            if cur_obj == expected_obj:
                report_ok(loc)
            else:
                report_pending(loc, f"update model={model_id}")
                if apply:
                    updates_by_jar.setdefault(jar_name, {})[entry] = _format_json(expected_obj)
        else:
            report_pending(loc, f"add model={model_id}")
            if apply:
                additions_by_jar.setdefault(jar_name, {})[entry] = _format_json(expected_obj)

    # 5. NTGL GeckoLib format_version 1.21.110 -> 1.21.20 (8 files)
    with zipfile.ZipFile(mods_dir / NTGL_JAR, "r") as zf:
        for entry in NTGL_GEO_ENTRIES:
            loc = f"{NTGL_JAR} :: {entry}"
            if entry not in jar_names_cache[NTGL_JAR]:
                raise RuntimeError(f"{NTGL_JAR}: missing geo entry {entry}")
            raw_text = zf.read(entry).decode("utf-8")
            parsed = json.loads(raw_text)
            cur_ver = parsed.get("format_version") if isinstance(parsed, dict) else None
            if cur_ver == GEO_TARGET_VERSION and "1.21.110" not in raw_text:
                report_ok(loc)
            elif cur_ver == "1.21.110":
                new_text, count = GEO_VERSION_RE.subn(rf"\g<1>{GEO_TARGET_VERSION}\g<2>", raw_text)
                if count != 1:
                    raise RuntimeError(f"{loc}: expected 1 format_version match, got {count}")
                re_parsed = json.loads(new_text)
                if re_parsed.get("format_version") != GEO_TARGET_VERSION:
                    raise RuntimeError(f"{loc}: post-replace format_version mismatch")
                report_pending(loc, f"format_version 1.21.110->{GEO_TARGET_VERSION}")
                if apply:
                    updates_by_jar.setdefault(NTGL_JAR, {})[entry] = new_text.encode("utf-8")
            else:
                raise RuntimeError(f"{loc}: unexpected format_version {cur_ver!r}")

    # 6. Supplementaries ASM spectator guard (2 classes)
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    with tempfile.TemporaryDirectory(prefix="swarm_p2m_models_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_meta: dict[str, tuple[str, str]] = {}

        with zipfile.ZipFile(mods_dir / SUPP_JAR, "r") as zf:
            for key, jar_name, cls_entry in ASM_TARGETS:
                if cls_entry not in jar_names_cache[jar_name]:
                    raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                tmp_cls = work_dir / f"{key}.class"
                tmp_cls.write_bytes(zf.read(cls_entry))
                key_to_file[key] = tmp_cls
                key_to_meta[key] = (jar_name, cls_entry)
                cli_args.extend([key, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2mModelsAsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            jar_name, cls_entry = key_to_meta[key]
            loc = f"{jar_name} :: {cls_entry}"
            if status == "OK":
                report_ok(loc)
            elif status == "PENDING":
                report_pending(loc, "add spectator guard")
            elif status == "PATCHED":
                report_pending(loc, "add spectator guard")
                updates_by_jar.setdefault(jar_name, {})[cls_entry] = key_to_file[key].read_bytes()
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

    if apply:
        jars_to_write = sorted(set(updates_by_jar) | set(additions_by_jar) | set(deletions_by_jar))
        for jar_name in jars_to_write:
            rewrite_outer_jar(
                mods_dir / jar_name,
                updates_by_jar.get(jar_name, {}),
                additions_by_jar.get(jar_name, {}),
                deletions_by_jar.get(jar_name, set()),
            )
        print(
            f"SUMMARY: applied {patched_sites}/{total_checks} site(s) across "
            f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
        )
        return 0

    print(f"Checked {len(unique_jars)} jar(s) ({total_checks} site(s)): {problems} problem(s).")
    return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Wave G2D (#476) MaterialBaker/ModelManager/ntgl/Supplementaries patcher."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(_default_java()), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(_default_javac()), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 2
    try:
        return run_patcher(
            mods_dir=mods_dir,
            apply=args.apply,
            asm_dir=Path(args.asm_dir),
            java_exe=Path(args.java),
            javac_exe=Path(args.javac),
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
