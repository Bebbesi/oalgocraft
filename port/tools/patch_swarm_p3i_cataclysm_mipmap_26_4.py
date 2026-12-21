#!/usr/bin/env python3
"""p3i: Fix L_Enders_Cataclysm non-power-of-two / <16x16 block & item sprites (MC 26.4).

Root cause:
  MC 26.4 SpriteLoader computes the blocks atlas mipmap level from the minimum
  ``Integer.lowestOneBit(width)`` / ``Integer.lowestOneBit(height)`` across every
  sprite stitched into ``minecraft:textures/atlas/blocks.png``.
  ``L_Enders_Cataclysm-26.4-3.33.jar`` contains 18 GUI head sprites under
  ``assets/cataclysm/textures/block/gui_{aptrgangr_head,draugr_head,kobolediator_skull}_*.png``
  with dimensions ``10x7``, ``12x7``, ``10x12``, ``8x9``, and ``8x8`` (all < 16x16,
  with odd dimensions 7 and 9 having ``lowestOneBit == 1``), forcing the entire
  global ``blocks.png`` atlas from ``miplevel 4 -> 0``.

Fix (pure stdlib, content-matched, deterministic, idempotent):
  1. Scans ALL PNGs under ``assets/cataclysm/textures/block/`` and
     ``assets/cataclysm/textures/item/`` (respecting ``.mcmeta`` animation frame
     dimensions). For every sprite whose frame has ``mip < 4``
     (``min(fw & -fw, fh & -fh) < 16``), pads the sprite onto a transparent
     ``(0, 0, 0, 0)`` canvas anchored at top-left ``(0, 0)`` whose dimensions are
     multiples of 16 (``16x16`` for all ``<= 16`` sprites), restoring global
     ``miplevel = 4``.
  2. Updates face ``uv`` coordinates in ``assets/cataclysm/models/**/*.json``
     (specifically ``aptrgangr_head.json``, ``draugr_head.json``,
     ``kobolediator_skull.json``, and any other model referencing a padded sprite)
     from ``[0, 0, 16, 16]`` to ``[0, 0, orig_w * 16 / new_w, orig_h * 16 / new_h]``
     so the 3D head models render pixel-identically with zero distortion or
     transparent border artifacts.
  3. Produces byte-for-byte identical PNGs and model JSONs to the updated
     ``patch_swarm_p3h_visual_models_wave2_26_4.py`` ``plan_cataclysm`` so both
     patchers are strictly commutative in any order.

Usage:
  python -B patch_swarm_p3i_cataclysm_mipmap_26_4.py --check <mods_dir_or_jar>...
  python -B patch_swarm_p3i_cataclysm_mipmap_26_4.py --apply <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

CATACLYSM_MARKER = "assets/cataclysm/textures/entity/draugar/aptrgangr.png"
CATACLYSM_GUI_PREFIX = "assets/cataclysm/textures/block/gui_"

# Known exact (w, h) face regions of the 3 Cataclysm GUI head models so UV healing
# stays deterministic even if PNGs were pre-padded to 16x16 without UV updates.
KNOWN_HEAD_FACE_DIMS: dict[str, tuple[int, int]] = {
    "cataclysm:block/gui_aptrgangr_head_up": (8, 8),
    "cataclysm:block/gui_aptrgangr_head_down": (8, 8),
    "cataclysm:block/gui_aptrgangr_head_east": (8, 9),
    "cataclysm:block/gui_aptrgangr_head_north": (8, 9),
    "cataclysm:block/gui_aptrgangr_head_west": (8, 9),
    "cataclysm:block/gui_aptrgangr_head_south": (8, 9),
    "cataclysm:block/gui_draugr_head_up": (8, 8),
    "cataclysm:block/gui_draugr_head_down": (8, 8),
    "cataclysm:block/gui_draugr_head_east": (8, 8),
    "cataclysm:block/gui_draugr_head_north": (8, 8),
    "cataclysm:block/gui_draugr_head_west": (8, 8),
    "cataclysm:block/gui_draugr_head_south": (8, 8),
    "cataclysm:block/gui_kobolediator_skull_up": (10, 12),
    "cataclysm:block/gui_kobolediator_skull_down": (10, 12),
    "cataclysm:block/gui_kobolediator_skull_east": (12, 7),
    "cataclysm:block/gui_kobolediator_skull_north": (10, 7),
    "cataclysm:block/gui_kobolediator_skull_west": (12, 7),
    "cataclysm:block/gui_kobolediator_skull_south": (10, 7),
}


def dump_json(obj) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def mip_level(fw: int, fh: int) -> int:
    m = min(fw & -fw, fh & -fh)
    lvl = 0
    while (1 << (lvl + 1)) <= m:
        lvl += 1
    return lvl


def sprite_frame_dims(w: int, h: int, mcmeta_bytes: bytes | None) -> tuple[int, int]:
    if mcmeta_bytes is None:
        return (w, h)
    try:
        meta = json.loads(mcmeta_bytes.decode("utf-8-sig"))
        anim = meta.get("animation")
        if not isinstance(anim, dict):
            return (w, h)
        fw = anim.get("width")
        fh = anim.get("height")
        if isinstance(fw, int) and isinstance(fh, int) and fw > 0 and fh > 0:
            return (fw, fh)
        if isinstance(fw, int) and fw > 0:
            return (fw, fw)
        if isinstance(fh, int) and fh > 0:
            return (fh, fh)
        return (w, w)
    except Exception:
        return (w, h)


def decode_png_rgba(data: bytes) -> tuple[int, int, list[list[tuple[int, int, int, int]]]]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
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
            w, h, bd, ctype, _comp, _flt, interlace = struct.unpack(">IIBBBBB", ch[:13])
            if interlace != 0:
                raise ValueError(f"interlaced PNG unsupported (interlace={interlace})")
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


def pad_rgba_to_multiple_16(
    w: int, h: int, rows: list[list[tuple[int, int, int, int]]]
) -> tuple[int, int, bytes]:
    tw = max(16, ((w + 15) // 16) * 16)
    th = max(16, ((h + 15) // 16) * 16)
    transparent = (0, 0, 0, 0)
    out_rows: list[list[tuple[int, int, int, int]]] = []
    for y in range(th):
        if y < h:
            out_rows.append(rows[y] + [transparent] * (tw - w))
        else:
            out_rows.append([transparent] * tw)
    return tw, th, encode_png_rgba(out_rows)


def entry_to_sprite_id(entry_name: str) -> str:
    # assets/<ns>/textures/<path>.png -> <ns>:<path>
    parts = entry_name.split("/", 3)
    ns = parts[1]
    rel = parts[3][:-4]
    return f"{ns}:{rel}"


def resolve_texture_ref(textures: dict[str, str], ref: str) -> str:
    seen: set[str] = set()
    cur = ref
    while isinstance(cur, str) and cur.startswith("#") and cur not in seen:
        seen.add(cur)
        cur = textures.get(cur[1:], cur)
    if isinstance(cur, str) and ":" not in cur and not cur.startswith("#"):
        cur = f"minecraft:{cur}"
    return cur


def _uv_val(orig: int, new_dim: int) -> int | float:
    num = orig * 16
    if num % new_dim == 0:
        return num // new_dim
    return round(num / new_dim, 4)


def plan_cataclysm_mipmap(z: zipfile.ZipFile) -> tuple[dict[str, bytes], int, int]:
    names = set(z.namelist())
    changes: dict[str, bytes] = {}
    padded_sprites: dict[str, tuple[int, int, int, int]] = {}
    padded_count = 0

    for name in sorted(names):
        if not name.endswith(".png"):
            continue
        if not (
            name.startswith("assets/cataclysm/textures/block/")
            or name.startswith("assets/cataclysm/textures/item/")
        ):
            continue
        raw = z.read(name)
        if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n":
            continue
        w, h = struct.unpack(">II", raw[16:24])
        mcmeta_name = name + ".mcmeta"
        mcmeta = z.read(mcmeta_name) if mcmeta_name in names else None
        fw, fh = sprite_frame_dims(w, h, mcmeta)
        if mip_level(fw, fh) >= 4:
            continue
        if mcmeta is not None:
            raise RuntimeError(
                f"Animated sprite {name} ({w}x{h}, frame {fw}x{fh}) has mip<4; manual review required"
            )
        dw, dh, rows = decode_png_rgba(raw)
        tw, th, new_png = pad_rgba_to_multiple_16(dw, dh, rows)
        changes[name] = new_png
        padded_sprites[entry_to_sprite_id(name)] = (dw, dh, tw, th)
        padded_count += 1

    # Also include known 16x16-padded GUI head sprites so model UV repair is idempotent
    # even if PNGs were already padded without updating their face UVs.
    uv_targets: dict[str, tuple[int, int, int, int]] = dict(padded_sprites)
    for sprite_id, (kw, kh) in KNOWN_HEAD_FACE_DIMS.items():
        if sprite_id in uv_targets:
            continue
        ns, rel = sprite_id.split(":", 1)
        epath = f"assets/{ns}/textures/{rel}.png"
        if epath in names:
            raw = z.read(epath)
            if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n":
                pw, ph = struct.unpack(">II", raw[16:24])
                if pw == 16 and ph == 16:
                    uv_targets[sprite_id] = (kw, kh, 16, 16)

    models_updated = 0
    if uv_targets:
        for mname in sorted(names):
            if not (mname.startswith("assets/cataclysm/models/") and mname.endswith(".json")):
                continue
            orig_bytes = z.read(mname)
            try:
                obj = json.loads(orig_bytes.decode("utf-8-sig"))
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            textures = obj.get("textures")
            elements = obj.get("elements")
            if not isinstance(textures, dict) or not isinstance(elements, list):
                continue
            modified = False
            for elem in elements:
                if not isinstance(elem, dict):
                    continue
                faces = elem.get("faces")
                if not isinstance(faces, dict):
                    continue
                for face_data in faces.values():
                    if not isinstance(face_data, dict):
                        continue
                    tex_ref = face_data.get("texture")
                    if not isinstance(tex_ref, str):
                        continue
                    resolved = resolve_texture_ref(textures, tex_ref)
                    if resolved not in uv_targets:
                        continue
                    ow, oh, tw, th = uv_targets[resolved]
                    target_uv = [0, 0, _uv_val(ow, tw), _uv_val(oh, th)]
                    cur_uv = face_data.get("uv")
                    if cur_uv == [0, 0, 16, 16] and cur_uv != target_uv:
                        face_data["uv"] = target_uv
                        modified = True
            if modified:
                new_bytes = dump_json(obj)
                if new_bytes != orig_bytes:
                    changes[mname] = new_bytes
                    models_updated += 1

    return changes, padded_count, models_updated


def is_cataclysm_jar(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path, "r") as z:
            ns = set(z.namelist())
            return CATACLYSM_MARKER in ns or any(n.startswith(CATACLYSM_GUI_PREFIX) for n in ns)
    except zipfile.BadZipFile:
        return False


def discover_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            candidates = sorted(p.glob("*.jar"))
        elif p.is_file():
            candidates = [p]
        else:
            raise FileNotFoundError(f"Path not found: {raw}")
        for c in candidates:
            rc = c.resolve()
            if rc in seen:
                continue
            if is_cataclysm_jar(rc):
                seen.add(rc)
                found.append(rc)
    return found


def rewrite_jar(jar_path: Path, changes: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".p3i_cat_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            written: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in changes:
                    zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, changes[name])
                    written.add(name)
                else:
                    data = zin.read(name)
                    zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    zi.compress_type = info.compress_type
                    zi.external_attr = info.external_attr
                    zout.writestr(zi, data)
            for name in sorted(changes):
                if name not in written:
                    zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, changes[name])
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="p3i Cataclysm block/item mipmap=4 texture padding & UV fix")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Cataclysm jar needs patching")
    mode.add_argument("--apply", action="store_true", help="Apply mipmap padding and model UV updates in place")
    ap.add_argument("paths", nargs="+", help="Mods directory or jar path(s)")
    args = ap.parse_args(argv)

    try:
        jars = discover_jars(args.paths)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    if not jars:
        print("ERROR: No L_Enders_Cataclysm jar found in provided path(s)", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        try:
            with zipfile.ZipFile(jar, "r") as z:
                changes, padded_count, models_updated = plan_cataclysm_mipmap(z)
        except Exception as e:
            print(f"ERROR: {jar.name}: {e}", file=sys.stderr)
            return 2

        if not changes:
            print(f"ALREADY_PATCHED: {jar}")
            continue

        if args.check:
            print(
                f"NEEDS_PATCH: {jar} (sprites_to_pad={padded_count}, models_to_update={models_updated}, entries={len(changes)})"
            )
            pending += 1
        else:
            try:
                rewrite_jar(jar, changes)
            except Exception as e:
                print(f"ERROR: failed rewriting {jar}: {e}", file=sys.stderr)
                return 2
            print(
                f"PATCHED: {jar} (sprites_padded={padded_count}, models_updated={models_updated}, entries={len(changes)})"
            )

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
