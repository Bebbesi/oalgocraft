#!/usr/bin/env python3
"""p3g: Aether invisible GUI items (chest_mimic, treasure_chest, skyroot_bed) + Flux Networks
flux_storage energy bar overlay & dynamic network colour tint on MC 26.4 / NeoForge 26.4.0.32-beta.

Root causes & fixes:
  1. aether-26.4-1.5.10-neoforge.jar (data-only, deterministic):
     - ``aether:chest_mimic`` and ``aether:treasure_chest`` ship ``items/*.json`` pointing at
       ``aether:models/item/{chest_mimic,treasure_chest}.json`` which parent ``minecraft:item/chest``
       (display transforms + particle only, zero geometry in MC 26.4 because vanilla chests render
       via ``minecraft:special`` ``minecraft:chest``).
       Fix: rewrite ``assets/aether/items/chest_mimic.json`` to ``minecraft:special`` using
       ``minecraft:normal`` chest texture (matching ``ChestMimicRenderer``); copy Aether's
       ``textures/entity/tiles/chest/treasure_chest.png`` to
       ``textures/entity/chest/treasure_chest.png`` (auto-stitched onto ``Sheets.CHEST_SHEET`` by
       vanilla ``atlases/chests.json``) and rewrite ``assets/aether/items/treasure_chest.json`` to
       ``minecraft:special`` with ``"texture": "aether:treasure_chest"``.
     - ``aether:skyroot_bed`` ships ``items/skyroot_bed.json`` pointing at ``models/item/skyroot_bed``
       which parents ``minecraft:item/template_bed`` (display transforms only; vanilla removed
       ``BedSpecialRenderer`` in 26.4 and renders beds via ``minecraft:composite`` of
       ``template_bed_head`` + ``template_bed_foot`` block models).
       Fix: deterministically slice Aether's own 64x64 ``textures/entity/tiles/bed/skyroot_bed.png``
       into the 9 16x16 block face textures under ``assets/aether/textures/block/skyroot_bed_*.png``,
       add ``assets/aether/models/block/skyroot_bed_{head,foot}_item.json`` parenting vanilla's
       ``minecraft:block/template_bed_{head,foot}``, and update ``assets/aether/items/skyroot_bed.json``
       to ``minecraft:composite`` (identical structure to vanilla ``white_bed.json``). Existing
       ``models/block/skyroot_bed_{head,foot}.json`` are preserved untouched for block particles.

  2. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar (ASM + data, zero GL11):
     - PR #96 gave ``{basic,herculean,gargantuan}_flux_storage`` static block-frame item models with
       constant tint ``0xB2B2B2``, leaving ``FluxStorageItemRenderer`` as an empty stub. Charged
       storages (in inventory or the Flux GUI) render as empty dark frames without the glowing
       translucent energy bar, and network colours never update dynamically on items.
     - Fix:
       (a) Generate ``sonar/fluxnetworks/client/render/FluxColorTintSource`` implementing MC 26.4
           ``ItemTintSource`` (calls ``FluxColorHandler.getColorForItem(stack)`` with null-safe
           screen guard, returns ``ARGB.opaque(color)``).
       (b) Replace the empty stub ``sonar/fluxnetworks/client/render/FluxStorageItemRenderer``
           (+ ``$RenderData``, ``$Unbaked``, ``$EnergyGeometry``, ``$RegisterTint``, ``$RegisterSpecial``)
           implementing MC 26.4 ``SpecialModelRenderer<RenderData>``: extracts ``STORED_ENERGY``,
           ``FluxStorageBlock.getEnergyCapacity()``, and network colour; submits the translucent
           energy bar via ``SubmitNodeCollector.submitCustomGeometry`` using the mod's own
           ``FluxStorageRenderType.getType()`` and ``FluxStorageEntityRenderer.render(...)``.
       (c) Append one ``INVOKESTATIC FluxStorageItemRenderer.registerClientModels(RegisterEvent)``
           call at the end of ``ClientRegistration.registerClientRegistries(RegisterEvent)`` to
           register ``fluxnetworks:flux_color`` in ``ClientRegistries.ITEM_TINT_SOURCE_TYPE`` and
           ``fluxnetworks:flux_storage_energy`` in ``ClientRegistries.SPECIAL_MODEL_RENDERER_TYPE``.
       (d) Update ``assets/fluxnetworks/items/{basic,herculean,gargantuan}_flux_storage.json`` to
           ``minecraft:composite`` combining the dynamically tinted block model and the
           ``minecraft:special`` energy bar overlay; also wire ``fluxnetworks:flux_color`` onto
           ``flux_controller``, ``flux_configurator``, ``flux_plug``, and ``flux_point``.

Composes cleanly and order-independently with PR #96 (which uses ``may_replace=False``).

Usage:
  python -B patch_swarm_p3g_aether_flux_visuals_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3g_aether_flux_visuals_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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

AETHER_JAR = "aether-26.4-1.5.10-neoforge.jar"
FLUX_JAR = "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    r"C:\Users\ludov\Documents\OalgoCraft Server\libraries\org\ow2\asm",
    r"C:\oalgocraft-boot\server-w22-jdk26\libraries\org\ow2\asm",
]


def dump_json(obj) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# Pure-stdlib deterministic PNG decode / slice / encode for Aether skyroot_bed
# ---------------------------------------------------------------------------
def decode_png_rgba(data: bytes) -> tuple[int, int, list[list[tuple[int, int, int, int]]]]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    pos = 8
    idat = bytearray()
    w = h = bd = ctype = 0
    while pos < len(data):
        ln, chunk_type = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if chunk_type == b"IHDR":
            w, h, bd, ctype = struct.unpack(">IIBB", chunk[:10])
        elif chunk_type == b"IDAT":
            idat.extend(chunk)
    if bd != 8 or ctype not in (2, 6):
        raise ValueError(f"unsupported skyroot_bed PNG format: bd={bd} ctype={ctype}")
    bpp = 4 if ctype == 6 else 3
    stride = w * bpp
    raw = zlib.decompress(bytes(idat))
    if len(raw) != h * (stride + 1):
        raise ValueError("unexpected PNG decompressed size")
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
        if bpp == 4:
            rows.append([(prev[x * 4], prev[x * 4 + 1], prev[x * 4 + 2], prev[x * 4 + 3]) for x in range(w)])
        else:
            rows.append([(prev[x * 3], prev[x * 3 + 1], prev[x * 3 + 2], 255) for x in range(w)])
    return w, h, rows


def encode_png_rgba(rows: list[list[tuple[int, int, int, int]]]) -> bytes:
    h = len(rows)
    w = len(rows[0])
    raw = bytearray()
    for row in rows:
        raw.append(0)  # filter type 0 (None) -> deterministic
        for r, g, b, a in row:
            raw.extend((r, g, b, a))

    def make_chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return b"\x89PNG\r\n\x1a\n" + make_chunk(b"IHDR", ihdr) + make_chunk(b"IDAT", idat) + make_chunk(b"IEND", b"")


def slice_skyroot_bed_textures(bed_png: bytes) -> dict[str, bytes]:
    """Slice Aether's 64x64 entity bed sheet into the 9 16x16 MC 26.4 template_bed_* block textures."""
    w, h, src = decode_png_rgba(bed_png)
    if (w, h) != (64, 64):
        raise RuntimeError(f"expected 64x64 skyroot_bed.png, got {w}x{h}")

    def blank16() -> list[list[tuple[int, int, int, int]]]:
        return [[(0, 0, 0, 0)] * 16 for _ in range(16)]

    def copy_rect(x0: int, y0: int) -> list[list[tuple[int, int, int, int]]]:
        return [[src[y0 + y][x0 + x] for x in range(16)] for y in range(16)]

    def leg_face(leg_idx: int, col_offset: int) -> list[list[tuple[int, int, int, int]]]:
        # Entity leg blocks sit at x=50..62, y=leg_idx*6 .. leg_idx*6+6 (rows +3..+5 are 3x3 sides).
        y0 = leg_idx * 6 + 3
        x0 = 50 + col_offset
        return [[src[y0 + y][x0 + x] for x in range(3)] for y in range(3)]

    def leg_bottom(leg_idx: int) -> list[list[tuple[int, int, int, int]]]:
        y0 = leg_idx * 6
        x0 = 53
        return [[src[y0 + y][x0 + x] for x in range(3)] for y in range(3)]

    def blit(dst, patch, dx: int, dy: int) -> None:
        for py, row in enumerate(patch):
            for px, pxv in enumerate(row):
                dst[dy + py][dx + px] = pxv

    # 1. Flat 16x16 faces
    head_up = copy_rect(6, 6)
    foot_up = copy_rect(6, 28)
    bed_down = copy_rect(28, 6)

    # 2. head_north: rows 7..12 flipped vertically from (6..22, 0..6); legs at x=0..5 and x=10..15, y=13..15
    head_north = blank16()
    for sy in range(6):
        for sx in range(16):
            head_north[7 + (5 - sy)][sx] = src[sy][6 + sx]
    blit(head_north, leg_face(1, 0), 0, 13)
    blit(head_north, leg_face(1, 3), 3, 13)
    blit(head_north, leg_face(3, 6), 10, 13)
    blit(head_north, leg_face(3, 9), 13, 13)

    # 3. head_east: rows 7..12 rotated from (22..28, 6..22); leg at x=7..15, y=13..15
    head_east = blank16()
    for dy in range(6):
        for dx in range(16):
            head_east[7 + dy][dx] = src[6 + (15 - dx)][22 + dy]
    blit(head_east, leg_bottom(3), 7, 13)
    blit(head_east, leg_face(3, 3), 10, 13)
    blit(head_east, leg_face(3, 0), 13, 13)

    # 4. head_west: rows 7..12 rotated from (0..6, 6..22); leg at x=0..8, y=13..15
    head_west = blank16()
    for dy in range(6):
        for dx in range(16):
            head_west[7 + dy][dx] = src[6 + dx][5 - dy]
    blit(head_west, leg_face(1, 0), 0, 13)
    blit(head_west, leg_face(1, 3), 3, 13)
    blit(head_west, leg_bottom(1), 6, 13)

    # 5. foot_south: rows 7..12 flipped vertically from (22..38, 22..28); legs at x=0..5 and x=10..15, y=13..15
    foot_south = blank16()
    for sy in range(6):
        for sx in range(16):
            foot_south[7 + (5 - sy)][sx] = src[22 + sy][22 + sx]
    blit(foot_south, leg_face(0, 0), 0, 13)
    blit(foot_south, leg_face(0, 3), 3, 13)
    blit(foot_south, leg_face(2, 6), 10, 13)
    blit(foot_south, leg_face(2, 9), 13, 13)

    # 6. foot_east: rows 7..12 rotated from (22..28, 28..44); leg at x=0..8, y=13..15
    foot_east = blank16()
    for dy in range(6):
        for dx in range(16):
            foot_east[7 + dy][dx] = src[28 + (15 - dx)][22 + dy]
    blit(foot_east, leg_face(2, 0), 0, 13)
    blit(foot_east, leg_face(2, 3), 3, 13)
    blit(foot_east, leg_bottom(2), 6, 13)

    # 7. foot_west: rows 7..12 rotated from (0..6, 28..44); leg at x=7..15, y=13..15
    foot_west = blank16()
    for dy in range(6):
        for dx in range(16):
            foot_west[7 + dy][dx] = src[28 + dx][5 - dy]
    blit(foot_west, leg_bottom(0), 7, 13)
    blit(foot_west, leg_face(0, 3), 10, 13)
    blit(foot_west, leg_face(0, 0), 13, 13)

    base = "assets/aether/textures/block"
    return {
        f"{base}/skyroot_bed_head_up.png": encode_png_rgba(head_up),
        f"{base}/skyroot_bed_head_north.png": encode_png_rgba(head_north),
        f"{base}/skyroot_bed_head_east.png": encode_png_rgba(head_east),
        f"{base}/skyroot_bed_head_west.png": encode_png_rgba(head_west),
        f"{base}/skyroot_bed_foot_up.png": encode_png_rgba(foot_up),
        f"{base}/skyroot_bed_foot_south.png": encode_png_rgba(foot_south),
        f"{base}/skyroot_bed_foot_east.png": encode_png_rgba(foot_east),
        f"{base}/skyroot_bed_foot_west.png": encode_png_rgba(foot_west),
        f"{base}/skyroot_bed_down.png": encode_png_rgba(bed_down),
    }


def plan_aether(z: zipfile.ZipFile) -> dict[str, bytes]:
    ns = "assets/aether"
    names = set(z.namelist())
    for req in (
        f"{ns}/textures/entity/tiles/chest/treasure_chest.png",
        f"{ns}/textures/entity/tiles/bed/skyroot_bed.png",
    ):
        if req not in names:
            raise RuntimeError(f"missing expected Aether texture: {req}")

    out: dict[str, bytes] = {}
    out[f"{ns}/textures/entity/chest/treasure_chest.png"] = z.read(
        f"{ns}/textures/entity/tiles/chest/treasure_chest.png"
    )
    out.update(slice_skyroot_bed_textures(z.read(f"{ns}/textures/entity/tiles/bed/skyroot_bed.png")))

    out[f"{ns}/items/chest_mimic.json"] = dump_json(
        {
            "model": {
                "type": "minecraft:special",
                "base": "minecraft:item/chest",
                "model": {
                    "type": "minecraft:chest",
                    "texture": "minecraft:normal",
                },
            }
        }
    )
    out[f"{ns}/items/treasure_chest.json"] = dump_json(
        {
            "model": {
                "type": "minecraft:special",
                "base": "minecraft:item/chest",
                "model": {
                    "type": "minecraft:chest",
                    "texture": "aether:treasure_chest",
                },
            }
        }
    )
    out[f"{ns}/models/block/skyroot_bed_head_item.json"] = dump_json(
        {
            "parent": "minecraft:block/template_bed_head",
            "textures": {
                "particle": "aether:block/construction/skyroot_planks",
                "north": "aether:block/skyroot_bed_head_north",
                "east": "aether:block/skyroot_bed_head_east",
                "west": "aether:block/skyroot_bed_head_west",
                "up": "aether:block/skyroot_bed_head_up",
                "down": "aether:block/skyroot_bed_down",
            },
        }
    )
    out[f"{ns}/models/block/skyroot_bed_foot_item.json"] = dump_json(
        {
            "parent": "minecraft:block/template_bed_foot",
            "textures": {
                "particle": "aether:block/construction/skyroot_planks",
                "south": "aether:block/skyroot_bed_foot_south",
                "east": "aether:block/skyroot_bed_foot_east",
                "west": "aether:block/skyroot_bed_foot_west",
                "up": "aether:block/skyroot_bed_foot_up",
                "down": "aether:block/skyroot_bed_down",
            },
        }
    )
    out[f"{ns}/items/skyroot_bed.json"] = dump_json(
        {
            "model": {
                "type": "minecraft:composite",
                "models": [
                    {
                        "type": "minecraft:model",
                        "model": "aether:block/skyroot_bed_head_item",
                    },
                    {
                        "type": "minecraft:model",
                        "model": "aether:block/skyroot_bed_foot_item",
                        "transformation": {
                            "left_rotation": [0.0, 0.0, 0.0, 1.0],
                            "right_rotation": [0.0, 0.0, 0.0, 1.0],
                            "scale": [1.0, 1.0, 1.0],
                            "translation": [0.0, 0.0, 1.0],
                        },
                    },
                ],
            }
        }
    )
    return out


# ---------------------------------------------------------------------------
# Flux Networks ASM helper + data definitions
# ---------------------------------------------------------------------------
FLUX_ASM_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchFluxStorageRenderer implements Opcodes {
    static final String RENDER_PKG = "sonar/fluxnetworks/client/render/";
    static final String ITEM_RENDERER = RENDER_PKG + "FluxStorageItemRenderer";
    static final String RENDER_DATA = ITEM_RENDERER + "$RenderData";
    static final String UNBAKED = ITEM_RENDERER + "$Unbaked";
    static final String ENERGY_GEOM = ITEM_RENDERER + "$EnergyGeometry";
    static final String REG_TINT = ITEM_RENDERER + "$RegisterTint";
    static final String REG_SPECIAL = ITEM_RENDERER + "$RegisterSpecial";
    static final String TINT_SOURCE = RENDER_PKG + "FluxColorTintSource";
    static final String ENTITY_RENDERER = RENDER_PKG + "FluxStorageEntityRenderer";
    static final String RENDER_TYPE = RENDER_PKG + "FluxStorageRenderType";
    static final String COLOR_HANDLER = "sonar/fluxnetworks/client/FluxColorHandler";
    static final String DATA_COMPONENTS = "sonar/fluxnetworks/api/FluxDataComponents";
    static final String STORAGE_BLOCK = "sonar/fluxnetworks/common/block/FluxStorageBlock";
    static final String FLUX_MOD = "sonar/fluxnetworks/FluxNetworks";

    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String BLOCK_ITEM = "net/minecraft/world/item/BlockItem";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    static final String ITEM_TINT_SOURCE = "net/minecraft/client/color/item/ItemTintSource";
    static final String SPECIAL_RENDERER = "net/minecraft/client/renderer/special/SpecialModelRenderer";
    static final String SPECIAL_UNBAKED = SPECIAL_RENDERER + "$Unbaked";
    static final String BAKING_CONTEXT = SPECIAL_RENDERER + "$BakingContext";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String POSE = POSE_STACK + "$Pose";
    static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String CUSTOM_GEOM = SUBMIT_COLLECTOR + "$CustomGeometryRenderer";
    static final String MC_RENDER_TYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String ARGB = "net/minecraft/util/ARGB";
    static final String VECTOR3F = "org/joml/Vector3f";
    static final String CLIENT_REGISTRIES = "net/minecraft/client/core/registries/ClientRegistries";
    static final String REGISTER_EVENT = "net/neoforged/neoforge/registries/RegisterEvent";
    static final String REGISTER_HELPER = REGISTER_EVENT + "$RegisterHelper";
    static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    static final String DATA_COMP_TYPE = "net/minecraft/core/component/DataComponentType";
    static final int FALLBACK_RGB = 0xB2B2B2;

    public static void main(String[] args) throws Exception {
        Path clientRegPath = Path.of(args[0]);
        Path outDir = Path.of(args[1]);
        byte[] origClientReg = Files.readAllBytes(clientRegPath);
        byte[] patchedClientReg = patchClientRegistration(origClientReg);

        Files.write(outDir.resolve("ClientRegistration.class"), patchedClientReg);
        Files.write(outDir.resolve("FluxColorTintSource.class"), buildTintSource());
        Files.write(outDir.resolve("FluxStorageItemRenderer$RenderData.class"), buildRenderData());
        Files.write(outDir.resolve("FluxStorageItemRenderer$EnergyGeometry.class"), buildEnergyGeometry());
        Files.write(outDir.resolve("FluxStorageItemRenderer$Unbaked.class"), buildUnbaked());
        Files.write(outDir.resolve("FluxStorageItemRenderer$RegisterTint.class"), buildRegisterConsumer(
                REG_TINT, "flux_color", TINT_SOURCE));
        Files.write(outDir.resolve("FluxStorageItemRenderer$RegisterSpecial.class"), buildRegisterConsumer(
                REG_SPECIAL, "flux_storage_energy", UNBAKED));
        Files.write(outDir.resolve("FluxStorageItemRenderer.class"), buildItemRenderer());
        System.out.println(Arrays.equals(origClientReg, patchedClientReg) ? "0" : "1");
    }

    static byte[] patchClientRegistration(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("registerClientRegistries".equals(mn.name)
                    && ("(L" + REGISTER_EVENT + ";)V").equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("ClientRegistration.registerClientRegistries(RegisterEvent) not found");
        }
        if ((target.access & ACC_STATIC) == 0) {
            throw new IllegalStateException("ClientRegistration.registerClientRegistries must be static");
        }
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && ITEM_RENDERER.equals(min.owner)
                    && "registerClientModels".equals(min.name)) {
                return raw; // already patched
            }
        }
        int injected = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == RETURN) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(ALOAD, 0));
                add.add(new MethodInsnNode(INVOKESTATIC, ITEM_RENDERER, "registerClientModels",
                        "(L" + REGISTER_EVENT + ";)V", false));
                target.instructions.insertBefore(insn, add);
                injected++;
            }
        }
        if (injected == 0) {
            throw new IllegalStateException("no RETURN instruction in registerClientRegistries");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] buildTintSource() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, TINT_SOURCE, null, "java/lang/Object",
                new String[]{ITEM_TINT_SOURCE});
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + TINT_SOURCE + ";", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "MAP_CODEC", "L" + MAP_CODEC + ";", null, null).visitEnd();

        // <init>()
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // calculate(ItemStack, ClientLevel, LivingEntity) -> int
        mv = cw.visitMethod(ACC_PUBLIC, "calculate",
                "(L" + ITEM_STACK + ";L" + CLIENT_LEVEL + ";L" + LIVING_ENTITY + ";)I", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, ITEM_RENDERER, "safeColorForItem", "(L" + ITEM_STACK + ";)I", false);
        mv.visitMethodInsn(INVOKESTATIC, ARGB, "opaque", "(I)I", false);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // type() -> MapCodec
        mv = cw.visitMethod(ACC_PUBLIC, "type", "()L" + MAP_CODEC + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, TINT_SOURCE, "MAP_CODEC", "L" + MAP_CODEC + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // <clinit>()
        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, TINT_SOURCE);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, TINT_SOURCE, "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, TINT_SOURCE, "INSTANCE", "L" + TINT_SOURCE + ";");
        mv.visitFieldInsn(GETSTATIC, TINT_SOURCE, "INSTANCE", "L" + TINT_SOURCE + ";");
        mv.visitMethodInsn(INVOKESTATIC, MAP_CODEC, "unit", "(Ljava/lang/Object;)L" + MAP_CODEC + ";", false);
        mv.visitFieldInsn(PUTSTATIC, TINT_SOURCE, "MAP_CODEC", "L" + MAP_CODEC + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildRenderData() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, RENDER_DATA, null, "java/lang/Object", null);
        cw.visitOuterClass(ITEM_RENDERER, null, null);
        cw.visitInnerClass(RENDER_DATA, ITEM_RENDERER, "RenderData", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "color", "I", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "energy", "J", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "capacity", "J", null, null).visitEnd();

        // <init>(int color, long energy, long capacity)
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(IJJ)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitFieldInsn(PUTFIELD, RENDER_DATA, "color", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(LLOAD, 2);
        mv.visitFieldInsn(PUTFIELD, RENDER_DATA, "energy", "J");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(LLOAD, 4);
        mv.visitFieldInsn(PUTFIELD, RENDER_DATA, "capacity", "J");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // equals(Object) so ItemStackRenderState model identity caching distinguishes fill levels & colours
        mv = cw.visitMethod(ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
        mv.visitCode();
        Label notSame = new Label();
        Label retFalse = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IF_ACMPNE, notSame);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);
        mv.visitLabel(notSame);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(INSTANCEOF, RENDER_DATA);
        mv.visitJumpInsn(IFEQ, retFalse);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, RENDER_DATA);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "color", "I");
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "color", "I");
        mv.visitJumpInsn(IF_ICMPNE, retFalse);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "energy", "J");
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "energy", "J");
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFNE, retFalse);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "capacity", "J");
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "capacity", "J");
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFNE, retFalse);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);
        mv.visitLabel(retFalse);
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // hashCode()
        mv = cw.visitMethod(ACC_PUBLIC, "hashCode", "()I", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "color", "I");
        mv.visitIntInsn(BIPUSH, 31);
        mv.visitInsn(IMUL);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "energy", "J");
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Long", "hashCode", "(J)I", false);
        mv.visitInsn(IADD);
        mv.visitIntInsn(BIPUSH, 31);
        mv.visitInsn(IMUL);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "capacity", "J");
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Long", "hashCode", "(J)I", false);
        mv.visitInsn(IADD);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildEnergyGeometry() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_FINAL | ACC_SUPER, ENERGY_GEOM, null, "java/lang/Object", new String[]{CUSTOM_GEOM});
        cw.visitOuterClass(ITEM_RENDERER, null, null);
        cw.visitInnerClass(ENERGY_GEOM, ITEM_RENDERER, "EnergyGeometry", ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "color", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "overlay", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "energy", "J", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "capacity", "J", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "(IIJJ)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitFieldInsn(PUTFIELD, ENERGY_GEOM, "color", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitFieldInsn(PUTFIELD, ENERGY_GEOM, "overlay", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(LLOAD, 3);
        mv.visitFieldInsn(PUTFIELD, ENERGY_GEOM, "energy", "J");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(LLOAD, 5);
        mv.visitFieldInsn(PUTFIELD, ENERGY_GEOM, "capacity", "J");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "render", "(L" + POSE + ";L" + VERTEX_CONSUMER + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, ENERGY_GEOM, "color", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, ENERGY_GEOM, "overlay", "I");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, ENERGY_GEOM, "energy", "J");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, ENERGY_GEOM, "capacity", "J");
        mv.visitMethodInsn(INVOKESTATIC, ENTITY_RENDERER, "render",
                "(L" + POSE + ";L" + VERTEX_CONSUMER + ";IIJJ)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildUnbaked() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, UNBAKED, null, "java/lang/Object",
                new String[]{SPECIAL_UNBAKED});
        cw.visitOuterClass(ITEM_RENDERER, null, null);
        cw.visitInnerClass(UNBAKED, ITEM_RENDERER, "Unbaked", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + UNBAKED + ";", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "MAP_CODEC", "L" + MAP_CODEC + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "bake", "(L" + BAKING_CONTEXT + ";)L" + SPECIAL_RENDERER + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, ITEM_RENDERER, "INSTANCE", "L" + ITEM_RENDERER + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "type", "()L" + MAP_CODEC + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, UNBAKED, "MAP_CODEC", "L" + MAP_CODEC + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, UNBAKED);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, UNBAKED, "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, UNBAKED, "INSTANCE", "L" + UNBAKED + ";");
        mv.visitFieldInsn(GETSTATIC, UNBAKED, "INSTANCE", "L" + UNBAKED + ";");
        mv.visitMethodInsn(INVOKESTATIC, MAP_CODEC, "unit", "(Ljava/lang/Object;)L" + MAP_CODEC + ";", false);
        mv.visitFieldInsn(PUTSTATIC, UNBAKED, "MAP_CODEC", "L" + MAP_CODEC + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildRegisterConsumer(String internalName, String idPath, String codecOwner) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_FINAL | ACC_SUPER, internalName, null, "java/lang/Object",
                new String[]{"java/util/function/Consumer"});
        cw.visitOuterClass(ITEM_RENDERER, null, null);
        cw.visitInnerClass(internalName, ITEM_RENDERER, internalName.substring(internalName.indexOf('$') + 1),
                ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + internalName + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "accept", "(Ljava/lang/Object;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, REGISTER_HELPER);
        mv.visitLdcInsn(idPath);
        mv.visitMethodInsn(INVOKESTATIC, FLUX_MOD, "location", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false);
        mv.visitFieldInsn(GETSTATIC, codecOwner, "MAP_CODEC", "L" + MAP_CODEC + ";");
        mv.visitMethodInsn(INVOKEINTERFACE, REGISTER_HELPER, "register",
                "(L" + IDENTIFIER + ";Ljava/lang/Object;)V", true);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, internalName);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, internalName, "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, internalName, "INSTANCE", "L" + internalName + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildItemRenderer() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_SUPER, ITEM_RENDERER, null, "java/lang/Object",
                new String[]{SPECIAL_RENDERER});
        cw.visitInnerClass(RENDER_DATA, ITEM_RENDERER, "RenderData", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(UNBAKED, ITEM_RENDERER, "Unbaked", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(ENERGY_GEOM, ITEM_RENDERER, "EnergyGeometry", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(REG_TINT, ITEM_RENDERER, "RegisterTint", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(REG_SPECIAL, ITEM_RENDERER, "RegisterSpecial", ACC_STATIC | ACC_FINAL);
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + ITEM_RENDERER + ";", null, null).visitEnd();

        // <init>()
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public static int safeColorForItem(ItemStack stack)
        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "safeColorForItem", "(L" + ITEM_STACK + ";)I", null, null);
        mv.visitCode();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label catchNpe = new Label();
        Label notNull = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNONNULL, notNull);
        mv.visitLdcInsn(FALLBACK_RGB);
        mv.visitInsn(IRETURN);
        mv.visitLabel(notNull);
        mv.visitTryCatchBlock(tryStart, tryEnd, catchNpe, "java/lang/RuntimeException");
        mv.visitLabel(tryStart);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESTATIC, COLOR_HANDLER, "getColorForItem", "(L" + ITEM_STACK + ";)I", false);
        mv.visitLabel(tryEnd);
        mv.visitInsn(IRETURN);
        mv.visitLabel(catchNpe);
        mv.visitInsn(POP);
        mv.visitLdcInsn(FALLBACK_RGB);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public static void registerClientModels(RegisterEvent event)
        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "registerClientModels",
                "(L" + REGISTER_EVENT + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, CLIENT_REGISTRIES, "ITEM_TINT_SOURCE_TYPE", "L" + RESOURCE_KEY + ";");
        mv.visitFieldInsn(GETSTATIC, REG_TINT, "INSTANCE", "L" + REG_TINT + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, REGISTER_EVENT, "register",
                "(L" + RESOURCE_KEY + ";Ljava/util/function/Consumer;)V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, CLIENT_REGISTRIES, "SPECIAL_MODEL_RENDERER_TYPE", "L" + RESOURCE_KEY + ";");
        mv.visitFieldInsn(GETSTATIC, REG_SPECIAL, "INSTANCE", "L" + REG_SPECIAL + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, REGISTER_EVENT, "register",
                "(L" + RESOURCE_KEY + ";Ljava/util/function/Consumer;)V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public Object extractArgument(ItemStack stack)
        mv = cw.visitMethod(ACC_PUBLIC, "extractArgument", "(L" + ITEM_STACK + ";)Ljava/lang/Object;", null, null);
        mv.visitCode();
        Label retNull = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, retNull);
        // Long stored = (Long) stack.get(FluxDataComponents.STORED_ENERGY);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETSTATIC, DATA_COMPONENTS, "STORED_ENERGY", "L" + DATA_COMP_TYPE + ";");
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "get", "(L" + DATA_COMP_TYPE + ";)Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, "java/lang/Long");
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, retNull);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false);
        mv.visitVarInsn(LSTORE, 3);
        mv.visitVarInsn(LLOAD, 3);
        mv.visitInsn(LCONST_0);
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFLE, retNull);
        // Item item = stack.getItem(); if (!(item instanceof BlockItem)) return null;
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitVarInsn(ASTORE, 5);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitTypeInsn(INSTANCEOF, BLOCK_ITEM);
        mv.visitJumpInsn(IFEQ, retNull);
        // Block block = ((BlockItem) item).getBlock(); if (!(block instanceof FluxStorageBlock)) return null;
        mv.visitVarInsn(ALOAD, 5);
        mv.visitTypeInsn(CHECKCAST, BLOCK_ITEM);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_ITEM, "getBlock", "()L" + BLOCK + ";", false);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitTypeInsn(INSTANCEOF, STORAGE_BLOCK);
        mv.visitJumpInsn(IFEQ, retNull);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitTypeInsn(CHECKCAST, STORAGE_BLOCK);
        mv.visitMethodInsn(INVOKEVIRTUAL, STORAGE_BLOCK, "getEnergyCapacity", "()J", false);
        mv.visitVarInsn(LSTORE, 7);
        mv.visitVarInsn(LLOAD, 7);
        mv.visitInsn(LCONST_0);
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFLE, retNull);
        // int color = safeColorForItem(stack);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, ITEM_RENDERER, "safeColorForItem", "(L" + ITEM_STACK + ";)I", false);
        mv.visitVarInsn(ISTORE, 9);
        // return new RenderData(color, energy, capacity);
        mv.visitTypeInsn(NEW, RENDER_DATA);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(LLOAD, 3);
        mv.visitVarInsn(LLOAD, 7);
        mv.visitMethodInsn(INVOKESPECIAL, RENDER_DATA, "<init>", "(IJJ)V", false);
        mv.visitInsn(ARETURN);
        mv.visitLabel(retNull);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public void submit(Object arg, PoseStack poseStack, SubmitNodeCollector collector, int light, int overlay, boolean hasFoil, int outlineColor)
        mv = cw.visitMethod(ACC_PUBLIC, "submit",
                "(Ljava/lang/Object;L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";IIZI)V", null, null);
        mv.visitCode();
        Label done = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(INSTANCEOF, RENDER_DATA);
        mv.visitJumpInsn(IFEQ, done);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitTypeInsn(CHECKCAST, RENDER_DATA);
        mv.visitVarInsn(ASTORE, 8);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "energy", "J");
        mv.visitInsn(LCONST_0);
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFLE, done);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "capacity", "J");
        mv.visitInsn(LCONST_0);
        mv.visitInsn(LCMP);
        mv.visitJumpInsn(IFLE, done);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKESTATIC, RENDER_TYPE, "getType", "()L" + MC_RENDER_TYPE + ";", false);
        mv.visitTypeInsn(NEW, ENERGY_GEOM);
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "color", "I");
        mv.visitVarInsn(ILOAD, 5);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "energy", "J");
        mv.visitVarInsn(ALOAD, 8);
        mv.visitFieldInsn(GETFIELD, RENDER_DATA, "capacity", "J");
        mv.visitMethodInsn(INVOKESPECIAL, ENERGY_GEOM, "<init>", "(IIJJ)V", false);
        mv.visitMethodInsn(INVOKEINTERFACE, SUBMIT_COLLECTOR, "submitCustomGeometry",
                "(L" + POSE_STACK + ";L" + MC_RENDER_TYPE + ";L" + CUSTOM_GEOM + ";)V", true);
        mv.visitLabel(done);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public void getExtents(Consumer<Vector3fc> output) -> 8 unit cube corners [0..1]^3
        mv = cw.visitMethod(ACC_PUBLIC, "getExtents", "(Ljava/util/function/Consumer;)V", null, null);
        mv.visitCode();
        float[] c = {0.0f, 1.0f};
        for (float x : c) {
            for (float y : c) {
                for (float z : c) {
                    mv.visitVarInsn(ALOAD, 1);
                    mv.visitTypeInsn(NEW, VECTOR3F);
                    mv.visitInsn(DUP);
                    mv.visitLdcInsn(x);
                    mv.visitLdcInsn(y);
                    mv.visitLdcInsn(z);
                    mv.visitMethodInsn(INVOKESPECIAL, VECTOR3F, "<init>", "(FFF)V", false);
                    mv.visitMethodInsn(INVOKEINTERFACE, "java/util/function/Consumer", "accept",
                            "(Ljava/lang/Object;)V", true);
                }
            }
        }
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // <clinit>()
        mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, ITEM_RENDERER);
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, ITEM_RENDERER, "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, ITEM_RENDERER, "INSTANCE", "L" + ITEM_RENDERER + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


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


def compile_flux_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / "PatchFluxStorageRenderer.java"
    src.write_text(FLUX_ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def plan_flux(z: zipfile.ZipFile, cp: str, tmp: Path) -> dict[str, bytes]:
    ns = "assets/fluxnetworks"
    names = set(z.namelist())
    client_reg = "sonar/fluxnetworks/register/ClientRegistration.class"
    for req in (
        client_reg,
        "sonar/fluxnetworks/client/render/FluxStorageEntityRenderer.class",
        "sonar/fluxnetworks/client/render/FluxStorageRenderType.class",
        "sonar/fluxnetworks/client/FluxColorHandler.class",
        f"{ns}/models/block/basic_flux_storage.json",
        f"{ns}/models/block/herculean_flux_storage.json",
        f"{ns}/models/block/gargantuan_flux_storage.json",
    ):
        if req not in names:
            raise RuntimeError(f"missing expected FluxNetworks entry: {req}")

    work = tmp / "flux_asm"
    work.mkdir(exist_ok=True)
    reg_in = work / "ClientRegistration.in.class"
    reg_in.write_bytes(z.read(client_reg))
    subprocess.run(["java", "-cp", cp, "PatchFluxStorageRenderer", str(reg_in), str(work)], check=True, capture_output=True)

    pkg = "sonar/fluxnetworks/client/render"
    out: dict[str, bytes] = {
        client_reg: (work / "ClientRegistration.class").read_bytes(),
        f"{pkg}/FluxColorTintSource.class": (work / "FluxColorTintSource.class").read_bytes(),
        f"{pkg}/FluxStorageItemRenderer.class": (work / "FluxStorageItemRenderer.class").read_bytes(),
        f"{pkg}/FluxStorageItemRenderer$RenderData.class": (work / "FluxStorageItemRenderer$RenderData.class").read_bytes(),
        f"{pkg}/FluxStorageItemRenderer$EnergyGeometry.class": (work / "FluxStorageItemRenderer$EnergyGeometry.class").read_bytes(),
        f"{pkg}/FluxStorageItemRenderer$Unbaked.class": (work / "FluxStorageItemRenderer$Unbaked.class").read_bytes(),
        f"{pkg}/FluxStorageItemRenderer$RegisterTint.class": (work / "FluxStorageItemRenderer$RegisterTint.class").read_bytes(),
        f"{pkg}/FluxStorageItemRenderer$RegisterSpecial.class": (work / "FluxStorageItemRenderer$RegisterSpecial.class").read_bytes(),
    }

    dynamic_tints = [
        {"type": "minecraft:constant", "value": -1},
        {"type": "fluxnetworks:flux_color"},
    ]
    for tier in ("basic", "herculean", "gargantuan"):
        model_id = f"fluxnetworks:block/{tier}_flux_storage"
        out[f"{ns}/items/{tier}_flux_storage.json"] = dump_json(
            {
                "model": {
                    "type": "minecraft:composite",
                    "models": [
                        {
                            "type": "minecraft:model",
                            "model": model_id,
                            "tints": dynamic_tints,
                        },
                        {
                            "type": "minecraft:special",
                            "base": model_id,
                            "model": {
                                "type": "fluxnetworks:flux_storage_energy",
                            },
                        },
                    ],
                }
            }
        )
    for item_name in ("flux_controller", "flux_configurator", "flux_plug", "flux_point"):
        if f"{ns}/models/item/{item_name}.json" in names:
            out[f"{ns}/items/{item_name}.json"] = dump_json(
                {
                    "model": {
                        "type": "minecraft:model",
                        "model": f"fluxnetworks:item/{item_name}",
                        "tints": dynamic_tints,
                    }
                }
            )
    return out


# ---------------------------------------------------------------------------
# Deterministic atomic JAR rewriter
# ---------------------------------------------------------------------------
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


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3g_vis_", suffix=".jar", dir=str(jar.parent))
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
                if SIG_RE.match(info.filename) or info.filename in seen:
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


def pending_diff(jar: Path, desired: dict[str, bytes]) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        for path, data in desired.items():
            if path in names and z.read(path) == data:
                continue
            out[path] = data
    for path, data in out.items():
        if path.endswith(".json"):
            json.loads(data)
    return out


def collect_targets(paths: list[str]) -> list[tuple[str, Path]]:
    wanted = {AETHER_JAR: "aether", FLUX_JAR: "flux"}
    out: list[tuple[str, Path]] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.name in wanted:
                out.append((wanted[p.name], p))
            else:
                # Also match by content if jar filename differs
                with zipfile.ZipFile(p) as z:
                    ns = set(z.namelist())
                if "assets/aether/textures/entity/tiles/bed/skyroot_bed.png" in ns:
                    out.append(("aether", p))
                elif "sonar/fluxnetworks/register/ClientRegistration.class" in ns:
                    out.append(("flux", p))
        elif p.is_dir():
            for fname, kind in wanted.items():
                cand = p / fname
                if cand.is_file():
                    out.append((kind, cand))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    ap.add_argument("--asm-dir", default=None, help="directory containing ow2 asm jars (required for FluxNetworks)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: neither {AETHER_JAR} nor {FLUX_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        with tempfile.TemporaryDirectory(prefix="p3g_vis_") as td:
            tmp = Path(td)
            flux_cp: str | None = None
            if any(kind == "flux" for kind, _ in targets):
                flux_cp = compile_flux_helper(tmp, find_asm_cp(args.asm_dir))

            for kind, jar in targets:
                with zipfile.ZipFile(jar) as z:
                    desired = plan_aether(z) if kind == "aether" else plan_flux(z, flux_cp, tmp)
                changes = pending_diff(jar, desired)
                if not changes:
                    print(f"ALREADY_PATCHED: {jar}")
                elif args.check:
                    print(f"UNPATCHED: {jar} ({len(changes)} entries pending)")
                    rc = max(rc, 1)
                else:
                    write_jar(jar, changes)
                    with zipfile.ZipFile(jar) as z2:
                        desired2 = plan_aether(z2) if kind == "aether" else plan_flux(z2, flux_cp, tmp)
                    if pending_diff(jar, desired2):
                        raise RuntimeError(f"still pending after apply: {jar}")
                    print(f"PATCHED: {jar} ({len(changes)} entries)")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
