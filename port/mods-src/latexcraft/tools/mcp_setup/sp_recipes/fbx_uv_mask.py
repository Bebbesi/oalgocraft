"""Binary FBX per-material UV island rasterizer & nearest-island gutter dilator.

LatexCraft's FBXCraft runtime binds a single unified 1024x1024 LabPBR 1.3 triplet
(<piece>_base.png, <piece>_n.png, <piece>_s.png) across all material parts of an FBX.
In Substance 3D Painter, each FBX material becomes its own Texture Set (allowing
material-specific procedural recipes with zero cross-bleed). This module extracts exact
per-material UV triangles directly from binary FBX meshes (7100-7700) so multi-Texture-Set
Substance Painter exports composite cleanly into one seamless, dilated 1024x1024 atlas.
"""

from __future__ import annotations

from collections import defaultdict
import struct
import zlib
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def read_fbx_nodes(data: bytes) -> tuple[int, list[Any]]:
    magic = b"Kaydara FBX Binary  \x00\x1a\x00"
    if not data.startswith(magic):
        raise ValueError("Not a binary FBX file")
    version = struct.unpack_from("<I", data, 23)[0]
    is64 = version >= 7500
    pos = 27

    def read_prop(p: int) -> tuple[Any, int]:
        t = chr(data[p])
        p += 1
        if t == "Y":
            return struct.unpack_from("<h", data, p)[0], p + 2
        if t == "C":
            return bool(data[p]), p + 1
        if t == "I":
            return struct.unpack_from("<i", data, p)[0], p + 4
        if t == "F":
            return struct.unpack_from("<f", data, p)[0], p + 4
        if t == "D":
            return struct.unpack_from("<d", data, p)[0], p + 8
        if t == "L":
            return struct.unpack_from("<q", data, p)[0], p + 8
        if t in ("S", "R"):
            n = struct.unpack_from("<I", data, p)[0]
            p += 4
            val = data[p : p + n]
            return (val.decode("utf-8", "replace") if t == "S" else val), p + n
        if t in ("f", "d", "l", "i", "b"):
            arr_len, enc, comp_len = struct.unpack_from("<III", data, p)
            p += 12
            raw = data[p : p + comp_len]
            p += comp_len
            if enc == 1:
                raw = zlib.decompress(raw)
            fmt_map = {"f": "f", "d": "d", "l": "q", "i": "i", "b": "B"}
            vals = struct.unpack(f"<{arr_len}{fmt_map[t]}", raw)
            return vals, p
        raise ValueError(f"Unknown FBX property type {t!r} at offset {p}")

    def read_node(p: int) -> tuple[Any | None, int]:
        if is64:
            end_off, num_props, prop_list_len = struct.unpack_from("<QQQ", data, p)
            p += 24
        else:
            end_off, num_props, prop_list_len = struct.unpack_from("<III", data, p)
            p += 12
        name_len = data[p]
        p += 1
        if end_off == 0 and num_props == 0 and prop_list_len == 0 and name_len == 0:
            return None, p
        name = data[p : p + name_len].decode("utf-8", "replace")
        p += name_len
        props = []
        for _ in range(num_props):
            v, p = read_prop(p)
            props.append(v)
        children = []
        null_size = 25 if is64 else 13
        while p < end_off:
            if p + null_size <= end_off and data[p : p + null_size] == b"\x00" * null_size:
                p += null_size
                break
            child, p = read_node(p)
            if child is None:
                break
            children.append(child)
        return (name, props, children), end_off

    nodes = []
    while pos < len(data) - 25:
        node, pos = read_node(pos)
        if node is None:
            break
        nodes.append(node)
    return version, nodes


def rasterize_material_uv_masks(fbx_path: str, size: int = 1024) -> dict[str, np.ndarray]:
    """Return boolean (H, W) UV-coverage masks keyed by FBX material name."""
    with open(fbx_path, "rb") as f:
        data = f.read()
    _, nodes = read_fbx_nodes(data)
    objs = next((n for n in nodes if n[0] == "Objects"), None)
    conns = next((n for n in nodes if n[0] == "Connections"), None)
    if objs is None or conns is None:
        return {}

    geoms: dict[int, tuple[str, list[Any]]] = {}
    models: dict[int, str] = {}
    mats: dict[int, str] = {}
    for name, props, children in objs[2]:
        oid = props[0] if props else None
        oname = props[1].split("\x00")[0] if len(props) > 1 and isinstance(props[1], str) else ""
        if name == "Geometry":
            geoms[oid] = (oname, children)
        elif name == "Model":
            models[oid] = oname
        elif name == "Material":
            mats[oid] = oname

    model_mats: dict[int, list[str]] = defaultdict(list)
    geom_to_model: dict[int, int] = {}
    for cname, cprops, _ in conns[2]:
        if cname == "C" and len(cprops) >= 3 and cprops[0] == "OO":
            src, dst = cprops[1], cprops[2]
            if src in mats and dst in models:
                model_mats[dst].append(mats[src])
            if src in geoms and dst in models:
                geom_to_model[src] = dst

    draw_targets: dict[str, tuple[Image.Image, ImageDraw.ImageDraw]] = {}
    for gid, (_, children) in geoms.items():
        pvi = uvs = uv_idx = uv_map = mat_map = mat_idx = None
        for ch_name, ch_props, ch_kids in children:
            if ch_name == "PolygonVertexIndex" and ch_props:
                pvi = ch_props[0]
            elif ch_name == "LayerElementUV" and uvs is None:
                for u_name, u_props, _ in ch_kids:
                    if u_name == "UV" and u_props:
                        uvs = u_props[0]
                    elif u_name == "UVIndex" and u_props:
                        uv_idx = u_props[0]
                    elif u_name == "MappingInformationType" and u_props:
                        uv_map = u_props[0]
            elif ch_name == "LayerElementMaterial" and mat_idx is None:
                for m_name, m_props, _ in ch_kids:
                    if m_name == "MappingInformationType" and m_props:
                        mat_map = m_props[0]
                    elif m_name == "Materials" and m_props:
                        mat_idx = m_props[0]
        if not pvi or not uvs:
            continue
        mlist = model_mats.get(geom_to_model.get(gid, -1), ["DefaultMaterial"])
        polys: list[list[tuple[int, int]]] = []
        cur: list[tuple[int, int]] = []
        for lp_i, v in enumerate(pvi):
            if v < 0:
                cur.append((~v, lp_i))
                polys.append(cur)
                cur = []
            else:
                cur.append((v, lp_i))
        for pi, poly in enumerate(polys):
            if mat_idx:
                m_i = mat_idx[0] if mat_map == "AllSame" else mat_idx[min(pi, len(mat_idx) - 1)]
            else:
                m_i = 0
            mname = mlist[m_i] if m_i < len(mlist) else f"Material_{m_i}"
            if mname not in draw_targets:
                im = Image.new("L", (size, size), 0)
                draw_targets[mname] = (im, ImageDraw.Draw(im))
            pts = []
            for vi, lp_i in poly:
                if uv_map == "ByPolygonVertex":
                    ui = uv_idx[lp_i] if uv_idx is not None else lp_i
                else:
                    ui = uv_idx[vi] if uv_idx is not None else vi
                u = uvs[ui * 2]
                v_coord = uvs[ui * 2 + 1]
                pts.append((u * (size - 1), (1.0 - v_coord) * (size - 1)))
            if len(pts) >= 3:
                # Draw filled polygon plus 1px outline to avoid fractional subpixel seam gaps
                draw_targets[mname][1].polygon(pts, fill=255, outline=255)

    return {m: (np.array(im, dtype=np.uint8) > 0) for m, (im, _) in draw_targets.items()}


def dilate_rgb_or_rgba(img: np.ndarray, valid_mask: np.ndarray, iterations: int = 24) -> np.ndarray:
    """Fast iterative 8-neighbor gutter dilation so mipmaps never bleed across UV seams."""
    out = img.copy()
    filled = valid_mask.copy()
    if filled.all() or not filled.any():
        return out

    shifts = [
        (-1, 0), (1, 0), (0, -1), (0, 1),
        (-1, -1), (-1, 1), (1, -1), (1, 1),
    ]
    h, w = filled.shape
    for _ in range(iterations):
        if filled.all():
            break
        need = ~filled
        acc = np.zeros(out.shape, dtype=np.float32)
        cnt = np.zeros((h, w), dtype=np.float32)
        for dy, dx in shifts:
            src_y0 = max(0, -dy)
            src_y1 = min(h, h - dy)
            src_x0 = max(0, -dx)
            src_x1 = min(w, w - dx)
            dst_y0 = max(0, dy)
            dst_y1 = min(h, h + dy)
            dst_x0 = max(0, dx)
            dst_x1 = min(w, w + dx)
            m = filled[src_y0:src_y1, src_x0:src_x1]
            if not m.any():
                continue
            dst_need = need[dst_y0:dst_y1, dst_x0:dst_x1] & m
            if not dst_need.any():
                continue
            weight = dst_need.astype(np.float32)
            cnt[dst_y0:dst_y1, dst_x0:dst_x1] += weight
            if out.ndim == 3:
                acc[dst_y0:dst_y1, dst_x0:dst_x1] += (
                    out[src_y0:src_y1, src_x0:src_x1].astype(np.float32) * weight[..., None]
                )
            else:
                acc[dst_y0:dst_y1, dst_x0:dst_x1] += (
                    out[src_y0:src_y1, src_x0:src_x1].astype(np.float32) * weight
                )
        newly = cnt > 0
        if not newly.any():
            break
        if out.ndim == 3:
            out[newly] = np.clip(np.round(acc[newly] / cnt[newly, None]), 0, 255).astype(out.dtype)
        else:
            out[newly] = np.clip(np.round(acc[newly] / cnt[newly]), 0, 255).astype(out.dtype)
        filled |= newly
    return out
