#!/usr/bin/env python3
"""Production Substance 3D Painter 12.1.0 batch baking, procedural texturing, and LabPBR 1.3 pipeline
for all 13 Callie (DEFAULT) + 13 Zae (humanoid_slim) LatexCraft 3D FBX wearables.

Workflow per outfit (100% guarded SubstancePainterMCP API, zero raw Python execution):
  1. Create UVTile OpenPBR project (`OpenPBR_Coat.spt`, OpenGL tangent-space PerFragment, 1024px)
  2. Apply TOP-TO-BOTTOM transactional procedural layer recipes (`create_layer_recipe`) matched to
     each FBX material Texture Set role (`glossy_vulcanized_latex`, `armored_rubber`,
     `brushed_chrome`, `rubber_steel_armor`, `filter_canister`, `visor_glass`, `emissive_nv`,
     `boot_sole`, `crimson_lacquer_sole`, `reinforced_strap_latex`).
  3. Configure & run GPU 2x2 SSAA batch mesh-map baking (`Normal`, `WorldSpaceNormal`, `AO`,
     `Curvature`, `Position`, `Thickness`, `LowAsHigh=True`) across all Texture Sets.
  4. Apply real Substance Painter Smart Masks (`Occlusion Strong`, `Dirt Cavities`, `Edges Strong`,
     `Edges Scratched`, `Edges Blur`) and `mg_metal_edge_wear` generator AFTER baking so every
     mask binds live to the freshly baked 3D AO/Curvature maps, plus Triplanar seamless micro-detail
     resources (`lc_latex_micropore_height`, `lc_brushed_metal_height`, `lc_knurled_filter_height`,
     `lc_ballistic_rubber_height`, `lc_boot_tread_height`, `lc_latex_sheen_mask`).
  5. Export calibrated PBR maps via `Document channels + Normal + AO (No Alpha)` (1024x1024 PNG).
  6. Save verified Full `.spp` project.
  7. Composite multi-Texture-Set maps via exact binary FBX UV island rasterization + 20-pass
     gutter dilation into Minecraft/FBXCraft/Iris LabPBR 1.3 (`<piece>_{base,n,s}.png`).
  8. Render visual QA contact sheets (`callie_labpbr_sheet.png`, `zae_labpbr_sheet.png`).

Usage:
  py -3.14 -u sp_pipeline.py --profile callie --pieces gas_mask
  py -3.14 -u sp_pipeline.py --profile all --prefer-refined --install-to-mod
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

def _local_mcp_path(key: str, default: str) -> Path:
    val = os.environ.get(key, "").strip()
    if val:
        return Path(val)
    cfg = RECIPES_DIR.parent / ".mcp_paths.local.json"
    if cfg.is_file():
        data = json.loads(cfg.read_text(encoding="utf-8"))
        if data.get(key):
            return Path(str(data[key]))
    return Path(default)


RECIPES_DIR = Path(__file__).resolve().parent
SUB_MCP_SRC = _local_mcp_path("SP_MCP_DIR", str(Path.cwd() / "SubstancePainterMCP")) / "src"
STUDIO = _local_mcp_path("LC_3D_STUDIO", str(Path.cwd() / "latexcraft_3d_studio"))
MOD_TEX_ROOT = (
    RECIPES_DIR.parents[2]
    / "src"
    / "main"
    / "resources"
    / "assets"
    / "latexcraft"
    / "textures"
    / "fbx"
)
PAINTER_TEMPLATES_DIR = Path(
    os.environ.get(
        "SP_PAINTER_TEMPLATES_DIR",
        r"C:\Program Files\Adobe\Adobe Substance 3D Painter\resources\starter_assets\templates",
    )
)

ALL_PIECES = [
    "gas_mask",
    "tactical_gas_mask",
    "latex_catsuit",
    "latex_collar",
    "reinforced_collar",
    "latex_gloves",
    "latex_harness",
    "latex_boots",
    "latex_heels",
    "rubber_steel_helmet",
    "rubber_steel_chestplate",
    "rubber_steel_leggings",
    "rubber_steel_boots",
]

sys.path.insert(0, str(SUB_MCP_SRC))
sys.path.insert(0, str(RECIPES_DIR))

for _k in (
    "SP_MCP_EXPORT_ROOTS",
    "SP_MCP_PROJECT_ROOTS",
    "SP_MCP_MESH_ROOTS",
    "SP_MCP_BAKE_MESH_ROOTS",
    "SP_MCP_RESOURCE_ROOTS",
):
    os.environ[_k] = str(STUDIO)
os.environ.setdefault("SP_MCP_HOST", "localhost")
os.environ.setdefault("SP_MCP_PORT", "60041")
os.environ.setdefault("SP_MCP_TIMEOUT", "180")

from substance_painter_mcp.client import PainterRemote
from substance_painter_mcp.operations import PainterOperations

from generate_micro_textures import generate_all_resources
from labpbr_pack import classify_material_role, composite_outfit_labpbr, render_contact_sheet


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_studio_resources() -> tuple[Path, dict[str, Path]]:
    res_dir = STUDIO / "painter" / "resources"
    res_dir.mkdir(parents=True, exist_ok=True)
    tpl = res_dir / "OpenPBR_Coat.spt"
    if not tpl.is_file():
        src = PAINTER_TEMPLATES_DIR / "OpenPBR - Coat.spt"
        if not src.is_file():
            raise FileNotFoundError(f"Painter template missing: {src}")
        shutil.copy2(src, tpl)

    expected_micro = {
        "latex_micropore": res_dir / "lc_latex_micropore_height.png",
        "latex_sheen": res_dir / "lc_latex_sheen_mask.png",
        "brushed_metal": res_dir / "lc_brushed_metal_height.png",
        "knurled_filter": res_dir / "lc_knurled_filter_height.png",
        "ballistic_rubber": res_dir / "lc_ballistic_rubber_height.png",
        "boot_tread": res_dir / "lc_boot_tread_height.png",
    }
    if not all(p.is_file() for p in expected_micro.values()):
        generate_all_resources(res_dir, size=1024)
    return tpl, expected_micro


def map_recipe_to_openpbr(recipe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alias = {
        "Roughness": "SpecularRoughness",
        "Metallic": "BaseMetalness",
        "Emission": "EmissionColor",
    }
    out = []
    for item in recipe:
        n = dict(item)
        if n.get("channels"):
            n["channels"] = {alias.get(k, k): v for k, v in n["channels"].items()}
        if n.get("active_channels"):
            n["active_channels"] = [alias.get(k, k) for k in n["active_channels"]]
        if n.get("children"):
            n["children"] = map_recipe_to_openpbr(n["children"])
        out.append(n)
    return out


def flatten_fill_uids(nodes: list[dict[str, Any]], out: dict[str, int] | None = None) -> dict[str, int]:
    out = out if out is not None else {}
    for n in nodes:
        if n.get("type") == "FillLayerNode":
            out[n["name"]] = int(n["uid"])
        flatten_fill_uids(n.get("children") or [], out)
    return out


def discover_shelf_assets(ops: PainterOperations) -> dict[str, str]:
    def find_exact(query: str, exact_name: str, usage: str) -> str:
        res = ops.search_resources(query, limit=30, usage=usage)
        items = res.get("resources", [])
        for r in items:
            if r.get("name", "").lower() == exact_name.lower():
                return r["url"]
        if items:
            return items[0]["url"]
        raise RuntimeError(f"Substance Painter resource not found: {exact_name} ({usage})")

    return {
        "sm_occlusion_strong": find_exact("Occlusion Strong", "Occlusion Strong", "SMART_MASK"),
        "sm_dirt_cavities": find_exact("Dirt Cavities", "Dirt Cavities", "SMART_MASK"),
        "sm_edges_strong": find_exact("Edges Strong", "Edges Strong", "SMART_MASK"),
        "sm_edges_scratched": find_exact("Edges Scratched", "Edges Scratched", "SMART_MASK"),
        "sm_edges_blur": find_exact("Edges Blur", "Edges Blur", "SMART_MASK"),
        "sm_subtle_scratches": find_exact("Subtle Scratches", "Subtle Scratches", "SMART_MASK"),
        "sm_surface_worn": find_exact("Surface Worn", "Surface Worn", "SMART_MASK"),
        "gen_metal_edge_wear": find_exact("Metal Edge", "mg_metal_edge_wear/mg_metal_edge_wear", "GENERATOR"),
        "gen_curvature": find_exact("Curvature", "mg_curvature/mg_curvature", "GENERATOR"),
    }


def import_micro_session_resources(
    ops: PainterOperations, micro_paths: dict[str, Path]
) -> dict[str, str]:
    imported: dict[str, str] = {}
    for key, p in micro_paths.items():
        imp = ops.import_session_resource(str(p), usage="TEXTURE", name=f"lc_{key}", confirm=True)
        url = imp["resource"]["url"] if isinstance(imp.get("resource"), dict) else imp.get("url")
        imported[key] = url
    return imported


def resolve_mesh(profile: str, piece: str, prefer_refined: bool) -> tuple[Path, str]:
    refined = STUDIO / profile / "refined" / f"{piece}.fbx"
    source = STUDIO / profile / "source" / f"{piece}.fbx"
    if prefer_refined and refined.is_file():
        return refined, "refined"
    if source.is_file():
        return source, "source"
    if refined.is_file():
        return refined, "refined"
    raise FileNotFoundError(f"FBX not found for {profile}/{piece}: {refined} or {source}")


def process_outfit(
    ops: PainterOperations,
    profile: str,
    piece: str,
    tpl_path: Path,
    shelf: dict[str, str],
    micro_urls: dict[str, str],
    prefer_refined: bool = True,
    size_log2: int = 10,
    ssaa: int = 1,
    bake_only_non_normal_on_low: bool = False,
) -> dict[str, Any]:
    t_start = time.monotonic()
    mesh_path, mesh_kind = resolve_mesh(profile, piece, prefer_refined)
    mesh_hash = sha256_file(mesh_path)

    proj_dir = STUDIO / "painter" / "projects" / profile
    exp_dir = STUDIO / "painter" / "exports" / profile / piece
    staged_dir = STUDIO / "painter" / "staged" / profile
    backup_dir = STUDIO / "painter" / "backups"
    for d in (proj_dir, exp_dir, staged_dir, backup_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Avoid output_is_current_project collision if re-running the currently open piece
    target_spp = proj_dir / f"{piece}.spp"
    cur_info = ops.project_info()
    cur_path = Path(cur_info["path"]).resolve() if cur_info.get("open") and cur_info.get("path") else None
    working_spp = (
        proj_dir / f"{piece}_retex_{int(time.time())}.spp"
        if cur_path is not None and os.path.normcase(str(cur_path)) == os.path.normcase(str(target_spp.resolve()))
        else target_spp
    )

    kwargs: dict[str, Any] = dict(
        mesh_file_path=str(mesh_path),
        output_path=str(working_spp),
        template_file_path=str(tpl_path),
        settings={
            "normal_map_format": "OpenGL",
            "tangent_space_mode": "PerFragment",
            "project_workflow": "UVTile",
            "default_texture_resolution": 1 << size_log2,
            "import_cameras": False,
        },
        overwrite=True,
        confirm=True,
    )
    if cur_info.get("open"):
        kwargs["replace_current"] = True
        kwargs["backup_current_path"] = str(backup_dir / f"rolling_prev_{int(time.time()*1000)%100000}.spp")
        kwargs["overwrite_backup"] = True

    # 1. Create OpenPBR UVTile project
    job = ops.create_project(**kwargs)
    for _ in range(180):
        raw = ops.get_project_creation_job(job["job_id"])
        j = raw.get("job") or raw
        if j.get("status") in ("success", "failed"):
            if j.get("status") != "success":
                raise RuntimeError(f"create_project failed for {profile}/{piece}: {raw}")
            break
        time.sleep(0.4)
    else:
        raise TimeoutError(f"create_project timed out for {profile}/{piece}")

    ts_list = ops.project_info()["texture_sets"]

    # 2. Apply TOP-TO-BOTTOM procedural recipes BEFORE baking (avoids Painter 12.1.0 post-bake color quirk)
    ts_fill_uids: dict[str, dict[str, int]] = {}
    ts_roles: dict[str, str] = {}
    for ts in ts_list:
        existing = ops.list_layers(texture_set=ts, recursive=False).get("layers", [])
        for lyr in existing:
            ops.delete_layer(int(lyr["uid"]))
        role = classify_material_role(ts)
        ts_roles[ts] = role
        raw_recipe = json.loads((RECIPES_DIR / f"{role}.json").read_text(encoding="utf-8"))
        recipe = map_recipe_to_openpbr(raw_recipe)
        created = ops.create_layer_recipe(recipe, texture_set=ts)
        ts_fill_uids[ts] = flatten_fill_uids(created["nodes"])

    # 3. Configure & execute GPU 2x2 SSAA mesh-map baking (6 maps per Texture Set)
    ops.set_baking_mesh_inputs(ts_list[0], low_as_high=True, confirm=True)
    bakers = ["Normal", "WorldSpaceNormal", "AO", "Curvature", "Position", "Thickness"]
    for ts in ts_list:
        ops.configure_baking(
            texture_set=ts,
            enabled=True,
            enabled_bakers=bakers,
            common_values={"OutputSize": [size_log2, size_log2], "DilationWidth": 16, "SubSampling": ssaa},
            confirm=True,
        )

    bjob = ops.start_batch_bake(ts_list, confirm=True)
    t_bake = time.monotonic()
    for _ in range(360):
        raw = ops.get_bake_job(bjob["job_id"])
        j = raw.get("job") or raw
        if j.get("status") in ("success", "failed", "cancelled"):
            if j.get("status") != "success":
                raise RuntimeError(f"start_batch_bake failed for {profile}/{piece}: {raw}")
            break
        time.sleep(0.5)
    else:
        raise TimeoutError(f"start_batch_bake timed out for {profile}/{piece}")
    bake_secs = time.monotonic() - t_bake

    # 4. Bind real Substance Painter Smart Masks & Generators AFTER baking + Triplanar micro-surface textures
    for ts in ts_list:
        role = ts_roles[ts]
        uids = ts_fill_uids[ts]
        for name, uid in uids.items():
            low = name.lower()
            # Micro-surface Height / Roughness with seamless Triplanar projection
            if "micropore" in low:
                ops.set_fill_resource(uid, micro_urls["latex_micropore"], channel="Height")
                ops.set_fill_projection(uid, "Triplanar", scale=[14.0, 14.0])
                ops.set_layer_properties(uid, opacity=0.18, channel="Height")
                ops.set_layer_properties(uid, opacity=0.20, channel="SpecularRoughness")
            elif "sheen_breakup" in low or "roughness_variation" in low:
                ops.set_fill_resource(uid, micro_urls["latex_sheen"], channel="SpecularRoughness")
                ops.set_fill_projection(uid, "Triplanar", scale=[4.5, 4.5])
                ops.set_layer_properties(uid, opacity=0.20, blending_mode="Overlay", channel="SpecularRoughness")
            elif "anisotropic" in low or "steel_anisotropic" in low:
                ops.set_fill_resource(uid, micro_urls["brushed_metal"], channel="Height")
                ops.set_fill_resource(uid, micro_urls["brushed_metal"], channel="SpecularRoughness")
                ops.set_fill_projection(uid, "Triplanar", scale=[9.0, 9.0])
                ops.set_layer_properties(uid, opacity=0.22, channel="Height")
                ops.set_layer_properties(uid, opacity=0.28, blending_mode="Overlay", channel="SpecularRoughness")
            elif "knurled" in low:
                ops.set_fill_resource(uid, micro_urls["knurled_filter"], channel="Height")
                ops.set_fill_projection(uid, "Triplanar", scale=[5.5, 5.5])
                ops.set_layer_properties(uid, opacity=0.40, channel="Height")
                ops.set_layer_properties(uid, opacity=0.25, channel="SpecularRoughness")
            elif "microweave" in low:
                ops.set_fill_resource(uid, micro_urls["ballistic_rubber"], channel="Height")
                ops.set_fill_projection(uid, "Triplanar", scale=[11.0, 11.0])
                ops.set_layer_properties(uid, opacity=0.30, channel="Height")
                ops.set_layer_properties(uid, opacity=0.22, channel="SpecularRoughness")
            elif "tread_grip" in low:
                ops.set_fill_resource(uid, micro_urls["boot_tread"], channel="Height")
                ops.set_fill_projection(uid, "Triplanar", scale=[5.0, 5.0])
                ops.set_layer_properties(uid, opacity=0.48, channel="Height")
                ops.set_layer_properties(uid, opacity=0.30, channel="SpecularRoughness")

            # Baked AO Crevice Darkening Smart Masks
            elif any(tok in low for tok in ("crevice", "_ao", "gasket_ao", "buckle_ao", "rim_ao")):
                sm = (
                    shelf["sm_dirt_cavities"]
                    if role in ("filter_canister", "rubber_steel_armor", "boot_sole")
                    else shelf["sm_occlusion_strong"]
                )
                ops.apply_smart_mask(uid, sm)
                ao_op = 0.80 if role in ("brushed_chrome", "rubber_steel_armor", "filter_canister") else 0.68
                ops.set_layer_properties(uid, opacity=ao_op, blending_mode="Multiply", channel="BaseColor")
                ops.set_layer_properties(uid, opacity=0.65, channel="SpecularRoughness")

            # Metallic Curvature Edge Wear & Specular Polish Smart Masks
            elif any(tok in low for tok in ("edge_wear", "worn_metal", "edge_specular_polish")):
                sm = shelf["sm_edges_scratched"] if role in ("rubber_steel_armor", "filter_canister") else shelf["sm_edges_strong"]
                ops.apply_smart_mask(uid, sm)
                edge_op = 0.52 if role == "brushed_chrome" else 0.62
                ops.set_layer_properties(uid, opacity=edge_op, channel="BaseColor")
                ops.set_layer_properties(uid, opacity=0.68, channel="SpecularRoughness")

            # Latex / Rubber / Visor / Sole Curvature Seam & Edge Highlights
            elif any(tok in low for tok in ("edge_highlight", "edge_sheen", "stitch_highlight", "fresnel_tint", "scuff_edge", "edge_specular")):
                sm = shelf["sm_edges_blur"] if role in ("glossy_vulcanized_latex", "visor_glass", "crimson_lacquer_sole") else shelf["sm_edges_strong"]
                ops.apply_smart_mask(uid, sm)
                op = 0.48 if role in ("visor_glass", "crimson_lacquer_sole") else 0.36
                ops.set_layer_properties(uid, opacity=op, channel="BaseColor")
                ops.set_layer_properties(uid, opacity=0.52, channel="SpecularRoughness")

            # Subtle Vulcanized Crimson Piping Accent on Raised Latex / Armored Seams
            elif "crimson_vulcanized_piping" in low or "crimson_tactical_trim" in low:
                ops.apply_smart_mask(uid, shelf["sm_edges_strong"])
                # Refined crimson seam glint: deep obsidian stays dominant & dye-clean while seams catch crimson edge light
                if role == "armored_rubber":
                    c_op = 0.28
                elif piece in ("latex_harness", "latex_collar", "reinforced_collar", "latex_boots", "latex_heels"):
                    c_op = 0.22
                else:
                    c_op = 0.14
                ops.set_layer_properties(uid, opacity=c_op, channel="BaseColor")

    # 5. Export PBR maps (clean stale pngs first)
    for old in exp_dir.glob("*.png"):
        old.unlink()

    exp = ops.export_textures(
        output_directory=str(exp_dir),
        preset="Document channels + Normal + AO (No Alpha)",
        texture_sets=ts_list,
        size_log2=size_log2,
        file_format="png",
        bit_depth="8",
        overwrite=True,
    )

    # 6. Save verified Full .spp
    ops.save_project(mode="Full", confirm=True)

    # 7. Composite multi-Texture-Set exports into unified 1024x1024 LabPBR 1.3 (_base, _n, _s)
    lab_report = composite_outfit_labpbr(
        fbx_path=mesh_path,
        export_dir=exp_dir,
        out_dir=staged_dir,
        piece_name=piece,
        texture_sets=ts_list,
        size=1 << size_log2,
    )

    # Clean up rolling backup file to keep disk lean
    bkp = kwargs.get("backup_current_path")
    if bkp and Path(bkp).is_file():
        try:
            Path(bkp).unlink()
        except OSError:
            pass

    elapsed = time.monotonic() - t_start
    return {
        "profile": profile,
        "piece": piece,
        "mesh_path": str(mesh_path),
        "mesh_kind": mesh_kind,
        "mesh_sha256": mesh_hash,
        "spp_path": str(working_spp),
        "texture_sets": ts_list,
        "roles": ts_roles,
        "exported_map_count": len(exp["files"]),
        "bake_seconds": round(bake_secs, 2),
        "total_seconds": round(elapsed, 2),
        "labpbr": lab_report,
    }


def install_staged_to_mod(profile: str, pieces: list[str]) -> list[str]:
    staged_dir = STUDIO / "painter" / "staged" / profile
    dest_dir = MOD_TEX_ROOT if profile == "callie" else (MOD_TEX_ROOT / "humanoid_slim")
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for piece in pieces:
        for suf in ("_base.png", "_n.png", "_s.png"):
            src = staged_dir / f"{piece}{suf}"
            if src.is_file():
                dst = dest_dir / f"{piece}{suf}"
                shutil.copy2(src, dst)
                copied.append(str(dst))
    return copied


def main() -> None:
    parser = argparse.ArgumentParser(description="LatexCraft Substance 3D Painter batch bake + LabPBR 1.3 pipeline")
    parser.add_argument("--profile", choices=["callie", "zae", "all"], default="all")
    parser.add_argument("--pieces", default="", help="Comma-separated subset of pieces (default: all 13)")
    parser.add_argument("--prefer-refined", action="store_true", default=True)
    parser.add_argument("--source-only", action="store_true", default=False)
    parser.add_argument("--refined-only", action="store_true", default=False, help="Skip pieces not yet in refined/")
    parser.add_argument("--skip-unchanged", action="store_true", default=False, help="Skip pieces whose mesh sha256 matches manifest")
    parser.add_argument("--ssaa", type=int, default=1, help="SubSampling enum: 0=None, 1=2x2, 2=4x4")
    parser.add_argument("--install-to-mod", action="store_true", default=False)
    args = parser.parse_args()

    prefer_refined = not args.source_only
    profiles = ["callie", "zae"] if args.profile == "all" else [args.profile]
    pieces = [p.strip() for p in args.pieces.split(",") if p.strip()] if args.pieces else list(ALL_PIECES)

    tpl_path, micro_paths = ensure_studio_resources()
    ops = PainterOperations(PainterRemote())
    st = ops.status()
    print(f"Connected to Substance 3D Painter {st['painter_version']} (API {st['python_api_version']}) on {st['host']}:{st['port']}", flush=True)

    shelf = discover_shelf_assets(ops)
    micro_urls = import_micro_session_resources(ops, micro_paths)
    print(f"Shelf Smart Masks ready ({len(shelf)}), Session Micro-Textures ready ({len(micro_urls)})", flush=True)

    manifest_path = STUDIO / "painter" / "bake_manifest.json"
    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    manifest.setdefault("painter_version", st["painter_version"])
    manifest.setdefault("outfits", {})

    for prof in profiles:
        ran_pieces = []
        for piece in pieces:
            if args.refined_only and not (STUDIO / prof / "refined" / f"{piece}.fbx").is_file():
                print(f"[SKIP] {prof}/{piece}: not yet in refined/", flush=True)
                continue
            mesh_path, mesh_kind = resolve_mesh(prof, piece, prefer_refined)
            mkey = f"{prof}/{piece}"
            if args.skip_unchanged and mkey in manifest["outfits"]:
                prev = manifest["outfits"][mkey]
                if prev.get("mesh_sha256") == sha256_file(mesh_path):
                    staged_ok = all(
                        (STUDIO / "painter" / "staged" / prof / f"{piece}{s}").is_file()
                        for s in ("_base.png", "_n.png", "_s.png")
                    )
                    if staged_ok:
                        print(f"[CACHED] {mkey} ({mesh_kind}, sha match)", flush=True)
                        ran_pieces.append(piece)
                        continue

            print(f"[RUN] {mkey} <- {mesh_kind} ({mesh_path.name}) ...", flush=True)
            res = process_outfit(
                ops=ops,
                profile=prof,
                piece=piece,
                tpl_path=tpl_path,
                shelf=shelf,
                micro_urls=micro_urls,
                prefer_refined=prefer_refined,
                size_log2=10,
                ssaa=args.ssaa,
            )
            manifest["outfits"][mkey] = res
            manifest["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            ran_pieces.append(piece)
            b = res["labpbr"]["bytes"]
            print(
                f"  [OK] {mkey} ({res['mesh_kind']}): {len(res['texture_sets'])} TS, "
                f"{res['exported_map_count']} SP maps, bake={res['bake_seconds']}s, total={res['total_seconds']}s | "
                f"base={b['base']//1024}KB n={b['normal']//1024}KB s={b['specular']//1024}KB",
                flush=True,
            )

        # Render contact sheet for all staged pieces of this profile
        staged_dir = STUDIO / "painter" / "staged" / prof
        staged_pieces = [p for p in ALL_PIECES if (staged_dir / f"{p}_base.png").is_file()]
        if staged_pieces:
            sheet_path = STUDIO / "painter" / "previews" / f"{prof}_labpbr_contact_sheet.png"
            render_contact_sheet(
                tex_dir=staged_dir,
                pieces=staged_pieces,
                out_path=sheet_path,
                title=f"LatexCraft Substance 3D Painter 12.1.0 - {prof.upper()} ({len(staged_pieces)}/13 LabPBR 1.3)",
                tile=200,
            )
            print(f"[SHEET] {sheet_path}", flush=True)

        if args.install_to_mod and ran_pieces:
            copied = install_staged_to_mod(prof, ran_pieces)
            print(f"[INSTALLED] {prof}: {len(copied)} LabPBR PNGs synced to mod textures/fbx", flush=True)


if __name__ == "__main__":
    main()
