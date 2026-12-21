#!/usr/bin/env python3
"""p3h: Wave 2 visual/model/texture/sprite fixes across 5 mods on MC 26.4.

Fixes (strictly commutative with all other swarm patchers — zero overlap with jei-fixer #54,
runtime-fixer, seared-fixer #35, or PRs #93-#104):

  1. ``adastra-26.4-1.16.26-neoforge.jar``:
     - Adds missing ``"particle"`` texture reference to the 6 models flagged in boot-log-analyst #48:
       ``block/{desh_fluid_pipe,ostrum_fluid_pipe,steel_cable,desh_cable}`` (``"#0"``),
       ``item/zip_gun`` (``"#0"``), ``item/ti_69`` (``"#1"``).
     - Eliminates ``AtlasManager`` ``Duplicate sprite ad_astra:sun`` warning (#48) between
       ``gui.png`` and ``paintings.png``: renames ``assets/ad_astra/textures/gui/sprites/sun.png``
       to ``assets/ad_astra/textures/gui/sprites/gui_sun.png`` and updates the single LDC ``"sun"``
       -> ``"gui_sun"`` in ``earth/terrarium/adastra/client/utils/GuiUtils.<clinit>`` before
       ``PUTSTATIC GuiUtils.SUN`` (keeping ``textures/painting/sun.png`` & ``painting_variant/sun``
       100% intact).
     - Replaces empty ``parent: builtin/entity`` on the 5 registered vehicle items
       (``tier_1_rocket``, ``tier_2_rocket``, ``tier_3_rocket``, ``tier_4_rocket``, ``tier_1_rover``)
       with clean 3D miniature rocket/rover item models using Ad Astra's own plating/metal textures.

  2. ``L_Enders_Cataclysm-26.4-3.33.jar`` (data-only):
     - Fixes the 3 registered invisible ``builtin/entity`` heads (``aptrgangr_head``, ``draugr_head``,
       ``kobolediator_skull``): deterministically slices the 6 exact head cube faces from
       ``aptrgangr.png`` (``texOffs(0,111)`` 8x9x8), ``draugr.png`` (``texOffs(0,0)`` 8x8x8), and
       ``kobolediator.png`` (``texOffs(24,119)`` 10x7x12) into ``assets/cataclysm/textures/block/gui_*``
       and writes clean 3D head models in ``models/item/`` (zero overlap with Tinkers heads).

  3. ``irons_spellbooks-26.4-3.16.4.jar`` (data-only):
     - Fixes the 2 registered invisible ``builtin/entity`` items:
       ``affinity_ring`` -> ``irons_spellbooks:item/affinity_ring_evocation`` (shipped model),
       ``pyrium_staff`` -> ``irons_spellbooks:item/pyrium_staff_haft`` (shipped model).

  4. ``neapolitan-26.4-6.1.0.jar`` (data-only):
     - Fixes registered invisible ``builtin/entity`` ``ice_cream`` -> ``minecraft:item/generated``
       with shipped ``neapolitan:item/neapolitan_ice_cream`` sprite.

  5. ``ars_additions-26.4-21.3.0.jar`` (data-only):
     - Fixes registered invisible ``builtin/entity`` ``warp_nexus`` -> clean 3D pedestal model
       using shipped ``ars_additions:block/warp_nexus`` texture.

Usage:
  python -B patch_swarm_p3h_visual_models_wave2_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3h_visual_models_wave2_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

ADASTRA_JAR = "adastra-26.4-1.16.26-neoforge.jar"
CATACLYSM_JAR = "L_Enders_Cataclysm-26.4-3.33.jar"
ISB_JAR = "irons_spellbooks-26.4-3.16.4.jar"
NEAPOLITAN_JAR = "neapolitan-26.4-6.1.0.jar"
ARS_ADD_JAR = "ars_additions-26.4-21.3.0.jar"

GUI_UTILS_CLS = "earth/terrarium/adastra/client/utils/GuiUtils.class"
OLD_SUN_PNG = "assets/ad_astra/textures/gui/sprites/sun.png"
NEW_SUN_PNG = "assets/ad_astra/textures/gui/sprites/gui_sun.png"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

HEAD_DISPLAY = {
    "gui": {"rotation": [30, 45, 0], "translation": [0, 3, 0], "scale": [0.9, 0.9, 0.9]},
    "ground": {"rotation": [0, 0, 0], "translation": [0, 3, 0], "scale": [0.5, 0.5, 0.5]},
    "fixed": {"rotation": [0, 180, 0], "translation": [0, 4, 0], "scale": [1.0, 1.0, 1.0]},
    "thirdperson_righthand": {"rotation": [45, 45, 0], "translation": [0, 3, 0], "scale": [0.5, 0.5, 0.5]},
    "firstperson_righthand": {"rotation": [0, 45, 0], "translation": [0, 3, 0], "scale": [0.6, 0.6, 0.6]},
    "head": {"rotation": [0, 180, 0], "translation": [0, 0, 0], "scale": [1.0, 1.0, 1.0]},
}


def dump_json(obj) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# Pure-stdlib deterministic PNG decode / crop / encode
# ---------------------------------------------------------------------------
def decode_png_rgba(data: bytes) -> tuple[int, int, list[list[tuple[int, int, int, int]]]]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    pos = 8
    idat = bytearray()
    plte: bytes | None = None
    trns: bytes | None = None
    w = h = bd = ctype = 0
    while pos < len(data):
        ln, ct = struct.unpack(">I4s", data[pos : pos + 8])
        ch = data[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if ct == b"IHDR":
            w, h, bd, ctype = struct.unpack(">IIBB", ch[:10])
        elif ct == b"PLTE":
            plte = ch
        elif ct == b"tRNS":
            trns = ch
        elif ct == b"IDAT":
            idat.extend(ch)
    if bd != 8 or ctype not in (2, 3, 6):
        raise ValueError(f"unsupported PNG format bd={bd} ctype={ctype}")
    bpp = {2: 3, 3: 1, 6: 4}[ctype]
    stride = w * bpp
    raw = zlib.decompress(bytes(idat))
    rows: list[list[tuple[int, int, int, int]]] = []
    prev = bytes(stride)
    idx = 0
    for _ in range(h):
        flt = raw[idx]
        idx += 1
        row = bytearray(raw[idx : idx + stride])
        idx += stride
        if flt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif flt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif flt != 0:
            raise ValueError(f"unsupported PNG filter {flt}")
        prev = bytes(row)
        if ctype == 6:
            rows.append([(prev[x * 4], prev[x * 4 + 1], prev[x * 4 + 2], prev[x * 4 + 3]) for x in range(w)])
        elif ctype == 2:
            rows.append([(prev[x * 3], prev[x * 3 + 1], prev[x * 3 + 2], 255) for x in range(w)])
        else:
            assert plte is not None
            pxs = []
            for x in range(w):
                ci = prev[x]
                r, g, b = plte[ci * 3 : ci * 3 + 3]
                a = trns[ci] if (trns and ci < len(trns)) else 255
                pxs.append((r, g, b, a))
            rows.append(pxs)
    return w, h, rows


def encode_png_rgba(rows: list[list[tuple[int, int, int, int]]]) -> bytes:
    h = len(rows)
    w = len(rows[0])
    raw = bytearray()
    for row in rows:
        raw.append(0)
        for r, g, b, a in row:
            raw.extend((r, g, b, a))

    def chunk(ct: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ct + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ct + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def crop_png_padded_16(src_rows, x0: int, y0: int, cw: int, ch: int) -> bytes:
    tw = max(16, ((cw + 15) // 16) * 16)
    th = max(16, ((ch + 15) // 16) * 16)
    transparent = (0, 0, 0, 0)
    out_rows: list[list[tuple[int, int, int, int]]] = []
    for y in range(th):
        if y < ch:
            out_rows.append([src_rows[y0 + y][x0 + x] for x in range(cw)] + [transparent] * (tw - cw))
        else:
            out_rows.append([transparent] * tw)
    return encode_png_rgba(out_rows)


# ---------------------------------------------------------------------------
# 1. Ad Astra (GuiUtils.SUN ASM + 6 particle refs + 5 vehicle models)
# ---------------------------------------------------------------------------
ADASTRA_ASM = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchAdAstraSun implements Opcodes {
    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        byte[] orig = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            throw new IllegalStateException("GuiUtils.<clinit> not found");
        }
        boolean foundTarget = false;
        boolean changed = false;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin
                    && fin.getOpcode() == PUTSTATIC
                    && "earth/terrarium/adastra/client/utils/GuiUtils".equals(fin.owner)
                    && "SUN".equals(fin.name)) {
                AbstractInsnNode prev1 = fin.getPrevious();
                AbstractInsnNode prev2 = prev1 != null ? prev1.getPrevious() : null;
                if (prev2 instanceof LdcInsnNode ldc) {
                    if ("sun".equals(ldc.cst)) {
                        ldc.cst = "gui_sun";
                        foundTarget = true;
                        changed = true;
                    } else if ("gui_sun".equals(ldc.cst)) {
                        foundTarget = true;
                    }
                }
            }
        }
        if (!foundTarget) {
            throw new IllegalStateException("GuiUtils.SUN LDC not found");
        }
        if (changed) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(p, cw.toByteArray());
        }
        System.out.println(changed ? "1" : "0");
    }
}
"""


def build_rocket_model(body_tex: str, fin_tex: str, nose_tex: str) -> bytes:
    return dump_json(
        {
            "parent": "minecraft:block/block",
            "textures": {
                "body": body_tex,
                "fin": fin_tex,
                "nose": nose_tex,
                "particle": body_tex,
            },
            "elements": [
                # Main rocket fuselage
                {
                    "from": [5, 3, 5],
                    "to": [11, 12, 11],
                    "faces": {d: {"texture": "#body"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                # Lower nose cone
                {
                    "from": [6, 12, 6],
                    "to": [10, 14, 10],
                    "faces": {d: {"texture": "#nose"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                # Tip of nose cone
                {
                    "from": [7, 14, 7],
                    "to": [9, 16, 9],
                    "faces": {d: {"texture": "#nose"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                # Engine thruster nozzle
                {
                    "from": [6.5, 1, 6.5],
                    "to": [9.5, 3, 9.5],
                    "faces": {d: {"texture": "#fin"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                # 4 rocket fins
                {
                    "from": [3, 1, 7.5],
                    "to": [5, 6, 8.5],
                    "faces": {d: {"texture": "#fin"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                {
                    "from": [11, 1, 7.5],
                    "to": [13, 6, 8.5],
                    "faces": {d: {"texture": "#fin"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                {
                    "from": [7.5, 1, 3],
                    "to": [8.5, 6, 5],
                    "faces": {d: {"texture": "#fin"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                {
                    "from": [7.5, 1, 11],
                    "to": [8.5, 6, 13],
                    "faces": {d: {"texture": "#fin"} for d in ("north", "east", "south", "west", "up", "down")},
                },
            ],
        }
    )


def build_rover_model() -> bytes:
    return dump_json(
        {
            "parent": "minecraft:block/block",
            "textures": {
                "chassis": "ad_astra:block/desh_plating",
                "trim": "ad_astra:block/steel_plating",
                "wheel": "ad_astra:block/encased_steel_block",
                "particle": "ad_astra:block/desh_plating",
            },
            "elements": [
                # Chassis body
                {
                    "from": [3, 3, 2],
                    "to": [13, 7, 14],
                    "faces": {d: {"texture": "#chassis"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                # Rollbar / cab roof
                {
                    "from": [4, 7, 5],
                    "to": [12, 10, 12],
                    "faces": {d: {"texture": "#trim"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                # 4 wheels
                {"from": [1, 1, 2], "to": [3, 5, 6], "faces": {d: {"texture": "#wheel"} for d in ("north", "east", "south", "west", "up", "down")}},
                {"from": [13, 1, 2], "to": [15, 5, 6], "faces": {d: {"texture": "#wheel"} for d in ("north", "east", "south", "west", "up", "down")}},
                {"from": [1, 1, 10], "to": [3, 5, 14], "faces": {d: {"texture": "#wheel"} for d in ("north", "east", "south", "west", "up", "down")}},
                {"from": [13, 1, 10], "to": [15, 5, 14], "faces": {d: {"texture": "#wheel"} for d in ("north", "east", "south", "west", "up", "down")}},
            ],
        }
    )


def plan_adastra(z: zipfile.ZipFile, cp: str, tmp: Path) -> tuple[dict[str, bytes], set[str]]:
    names = set(z.namelist())
    changes: dict[str, bytes] = {}
    deletes: set[str] = set()

    # 1. 6 missing particle texture refs
    particle_targets = {
        "assets/ad_astra/models/block/desh_fluid_pipe.json": "#0",
        "assets/ad_astra/models/block/ostrum_fluid_pipe.json": "#0",
        "assets/ad_astra/models/block/steel_cable.json": "#0",
        "assets/ad_astra/models/block/desh_cable.json": "#0",
        "assets/ad_astra/models/item/zip_gun.json": "#0",
        "assets/ad_astra/models/item/ti_69.json": "#1",
    }
    for path, ref in particle_targets.items():
        if path not in names:
            raise RuntimeError(f"expected Ad Astra model missing: {path}")
        obj = json.loads(z.read(path).decode("utf-8-sig"))
        tex = obj.get("textures") or {}
        if "particle" not in tex:
            obj["textures"] = {**tex, "particle": ref}
            changes[path] = dump_json(obj)

    # 2. Duplicate ad_astra:sun sprite
    if OLD_SUN_PNG in names:
        changes[NEW_SUN_PNG] = z.read(OLD_SUN_PNG)
        deletes.add(OLD_SUN_PNG)
    elif NEW_SUN_PNG not in names:
        raise RuntimeError(f"neither {OLD_SUN_PNG} nor {NEW_SUN_PNG} present in Ad Astra jar")

    if GUI_UTILS_CLS not in names:
        raise RuntimeError(f"missing {GUI_UTILS_CLS}")
    gfile = tmp / "GuiUtils.class"
    gfile.write_bytes(z.read(GUI_UTILS_CLS))
    res = subprocess.run(["java", "-cp", cp, "PatchAdAstraSun", str(gfile)], capture_output=True, text=True, check=True)
    if res.stdout.strip() == "1":
        changes[GUI_UTILS_CLS] = gfile.read_bytes()

    # 3. 5 invisible vehicle items (tier_1..4_rocket, tier_1_rover)
    rockets = {
        "tier_1_rocket": ("ad_astra:block/iron_plating", "ad_astra:block/steel_plating", "ad_astra:block/calorite_plating"),
        "tier_2_rocket": ("ad_astra:block/desh_plating", "ad_astra:block/steel_plating", "ad_astra:block/calorite_plating"),
        "tier_3_rocket": ("ad_astra:block/ostrum_plating", "ad_astra:block/steel_plating", "ad_astra:block/calorite_plating"),
        "tier_4_rocket": ("ad_astra:block/calorite_plating", "ad_astra:block/steel_plating", "ad_astra:block/desh_plating"),
    }
    for rname, (body_t, fin_t, nose_t) in rockets.items():
        mpath = f"assets/ad_astra/models/item/{rname}.json"
        desired = build_rocket_model(body_t, fin_t, nose_t)
        if mpath not in names or z.read(mpath) != desired:
            changes[mpath] = desired
    rover_path = "assets/ad_astra/models/item/tier_1_rover.json"
    rover_desired = build_rover_model()
    if rover_path not in names or z.read(rover_path) != rover_desired:
        changes[rover_path] = rover_desired

    return changes, deletes


# ---------------------------------------------------------------------------
# 2. Cataclysm 3 invisible heads (aptrgangr_head, draugr_head, kobolediator_skull)
# ---------------------------------------------------------------------------
def plan_cataclysm(z: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(z.namelist())
    changes: dict[str, bytes] = {}
    # (item_id, src_png, u0, v0, w, h, d, model_from, model_to)
    heads = [
        ("aptrgangr_head", "assets/cataclysm/textures/entity/draugar/aptrgangr.png", 0, 111, 8, 9, 8, [4, 0, 4], [12, 9, 12]),
        ("draugr_head", "assets/cataclysm/textures/entity/draugar/draugr.png", 0, 0, 8, 8, 8, [4, 0, 4], [12, 8, 12]),
        ("kobolediator_skull", "assets/cataclysm/textures/entity/koboleton/kobolediator.png", 24, 119, 10, 7, 12, [3, 0, 2], [13, 7, 14]),
    ]
    for item_id, src_png, u0, v0, bw, bh, bd, mfrom, mto in heads:
        if src_png not in names:
            raise RuntimeError(f"missing Cataclysm texture: {src_png}")
        _, _, rows = decode_png_rgba(z.read(src_png))
        # Minecraft ModelPart cube UV net:
        #   up:    (u0+d, v0, w, d)
        #   down:  (u0+d+w, v0, w, d)
        #   east:  (u0, v0+d, d, h)
        #   north: (u0+d, v0+d, w, h)
        #   west:  (u0+d+w, v0+d, d, h)
        #   south: (u0+2*d+w, v0+d, w, h)
        face_rects = {
            "up": (u0 + bd, v0, bw, bd),
            "down": (u0 + bd + bw, v0, bw, bd),
            "east": (u0, v0 + bd, bd, bh),
            "north": (u0 + bd, v0 + bd, bw, bh),
            "west": (u0 + bd + bw, v0 + bd, bd, bh),
            "south": (u0 + 2 * bd + bw, v0 + bd, bw, bh),
        }
        textures_map = {}
        for face, (rx, ry, rw, rh) in face_rects.items():
            tpath = f"assets/cataclysm/textures/block/gui_{item_id}_{face}.png"
            png_bytes = crop_png_padded_16(rows, rx, ry, rw, rh)
            if tpath not in names or z.read(tpath) != png_bytes:
                changes[tpath] = png_bytes
            textures_map[face] = f"cataclysm:block/gui_{item_id}_{face}"
        textures_map["particle"] = textures_map["north"]

        mpath = f"assets/cataclysm/models/item/{item_id}.json"
        model_bytes = dump_json(
            {
                "textures": textures_map,
                "display": HEAD_DISPLAY,
                "elements": [
                    {
                        "from": mfrom,
                        "to": mto,
                        "faces": {
                            f: {"uv": [0, 0, face_rects[f][2], face_rects[f][3]], "texture": f"#{f}"}
                            for f in ("north", "east", "south", "west", "up", "down")
                        },
                    }
                ],
            }
        )
        if mpath not in names or z.read(mpath) != model_bytes:
            changes[mpath] = model_bytes
    return changes, set()


# ---------------------------------------------------------------------------
# 3-5. Iron's Spellbooks, Neapolitan, Ars Additions (data-only)
# ---------------------------------------------------------------------------
def plan_isb(z: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(z.namelist())
    changes: dict[str, bytes] = {}
    pairs = {
        "assets/irons_spellbooks/items/affinity_ring.json": "irons_spellbooks:item/affinity_ring_evocation",
        "assets/irons_spellbooks/items/pyrium_staff.json": "irons_spellbooks:item/pyrium_staff_haft",
    }
    for path, model in pairs.items():
        mcheck = "assets/irons_spellbooks/models/" + model.split(":", 1)[1] + ".json"
        if mcheck not in names:
            raise RuntimeError(f"missing Iron's Spellbooks model: {mcheck}")
        desired = dump_json({"model": {"type": "minecraft:model", "model": model}})
        if path not in names or z.read(path) != desired:
            changes[path] = desired
    return changes, set()


def plan_neapolitan(z: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(z.namelist())
    tex = "assets/neapolitan/textures/item/neapolitan_ice_cream.png"
    if tex not in names:
        raise RuntimeError(f"missing Neapolitan texture: {tex}")
    mpath = "assets/neapolitan/models/item/ice_cream.json"
    desired = dump_json(
        {
            "parent": "minecraft:item/generated",
            "textures": {"layer0": "neapolitan:item/neapolitan_ice_cream"},
        }
    )
    if mpath not in names or z.read(mpath) != desired:
        return {mpath: desired}, set()
    return {}, set()


def plan_ars_additions(z: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(z.namelist())
    tex = "assets/ars_additions/textures/block/warp_nexus.png"
    if tex not in names:
        raise RuntimeError(f"missing Ars Additions texture: {tex}")
    mpath = "assets/ars_additions/models/item/warp_nexus.json"
    desired = dump_json(
        {
            "parent": "minecraft:block/block",
            "textures": {
                "all": "ars_additions:block/warp_nexus",
                "particle": "ars_additions:block/warp_nexus",
            },
            "elements": [
                {
                    "from": [2, 0, 2],
                    "to": [14, 3, 14],
                    "faces": {d: {"uv": [0, 0, 12, 3], "texture": "#all"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                {
                    "from": [4, 3, 4],
                    "to": [12, 13, 12],
                    "faces": {d: {"uv": [0, 3, 8, 13], "texture": "#all"} for d in ("north", "east", "south", "west", "up", "down")},
                },
                {
                    "from": [2, 13, 2],
                    "to": [14, 16, 14],
                    "faces": {d: {"uv": [0, 0, 12, 3], "texture": "#all"} for d in ("north", "east", "south", "west", "up", "down")},
                },
            ],
        }
    )
    if mpath not in names or z.read(mpath) != desired:
        return {mpath: desired}, set()
    return {}, set()


# ---------------------------------------------------------------------------
# JAR rewriter + CLI
# ---------------------------------------------------------------------------
def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        if any("asm-" in os.path.basename(j) and "tree" not in os.path.basename(j) for j in jars) and any(
            "asm-tree-" in os.path.basename(j) for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm + asm-tree) not found; pass --asm-dir (searched {dirs})")


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    unfolded = re.sub(r"\n ", "", text).strip("\n")
    sections = [s for s in re.split(r"\n{2,}", unfolded) if s.strip()]
    out_sections: list[str] = []
    for idx, sec in enumerate(sections):
        lines = [l for l in sec.split("\n") if l]
        if idx == 0:
            kept = [l for l in lines if "-Digest" not in l.split(":", 1)[0]]
            out_sections.append("\r\n".join(kept))
        elif not any("-Digest" in l.split(":", 1)[0] for l in lines):
            out_sections.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes], deletes: set[str]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3h_w2_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                if SIG_RE.match(info.filename) or info.filename in seen or info.filename in deletes:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if had_sig and info.filename == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            for path in sorted(set(changes) - seen):
                zi = zipfile.ZipInfo(path, date_time=ENTRY_TIME)
                zi.external_attr = 0o644 << 16
                put(zout, zi, changes[path], zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[tuple[str, Path]]:
    by_name = {
        ADASTRA_JAR: "adastra",
        CATACLYSM_JAR: "cataclysm",
        ISB_JAR: "isb",
        NEAPOLITAN_JAR: "neapolitan",
        ARS_ADD_JAR: "ars_additions",
    }
    out: list[tuple[str, Path]] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.name in by_name:
                out.append((by_name[p.name], p))
            else:
                with zipfile.ZipFile(p) as z:
                    ns = set(z.namelist())
                if GUI_UTILS_CLS in ns:
                    out.append(("adastra", p))
                elif "assets/cataclysm/textures/entity/draugar/aptrgangr.png" in ns:
                    out.append(("cataclysm", p))
                elif "assets/irons_spellbooks/models/item/affinity_ring_evocation.json" in ns:
                    out.append(("isb", p))
                elif "assets/neapolitan/textures/item/neapolitan_ice_cream.png" in ns:
                    out.append(("neapolitan", p))
                elif "assets/ars_additions/textures/block/warp_nexus.png" in ns:
                    out.append(("ars_additions", p))
        elif p.is_dir():
            for fname, kind in by_name.items():
                cand = p / fname
                if cand.is_file():
                    out.append((kind, cand))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or target jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: no wave-2 visual target jars found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        with tempfile.TemporaryDirectory(prefix="p3h_w2_") as td:
            tmp = Path(td)
            aa_cp: str | None = None
            if any(kind == "adastra" for kind, _ in targets):
                asm_cp = find_asm_cp(args.asm_dir)
                src = tmp / "PatchAdAstraSun.java"
                src.write_text(ADASTRA_ASM, encoding="utf-8")
                subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
                aa_cp = f"{tmp}{os.pathsep}{asm_cp}"

            for kind, jar in targets:
                with zipfile.ZipFile(jar) as z:
                    if kind == "adastra":
                        assert aa_cp is not None
                        changes, deletes = plan_adastra(z, aa_cp, tmp)
                    elif kind == "cataclysm":
                        changes, deletes = plan_cataclysm(z)
                    elif kind == "isb":
                        changes, deletes = plan_isb(z)
                    elif kind == "neapolitan":
                        changes, deletes = plan_neapolitan(z)
                    else:
                        changes, deletes = plan_ars_additions(z)

                for path, data in changes.items():
                    if path.endswith(".json"):
                        json.loads(data)

                if not changes and not deletes:
                    print(f"ALREADY_PATCHED: {jar}")
                elif args.check:
                    print(f"UNPATCHED: {jar} (+{len(changes)}/-{len(deletes)} entries pending)")
                    rc = max(rc, 1)
                else:
                    write_jar(jar, changes, deletes)
                    print(f"PATCHED: {jar} (+{len(changes)}/-{len(deletes)} entries)")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
