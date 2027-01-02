#!/usr/bin/env python3
"""Re-composite all 26 Callie+Zae Substance Painter PBR exports into hardened LabPBR 1.3,
sync to mod resources, render final QA contact sheets, and audit 100% of GlobalZeroDefectAuditTest
LabPBR invariants across all 78 PNGs.
"""

from __future__ import annotations

import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

RECIPES_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RECIPES_DIR))

from fbx_uv_mask import rasterize_material_uv_masks
from labpbr_pack import composite_outfit_labpbr, render_contact_sheet
from sp_pipeline import ALL_PIECES, MOD_TEX_ROOT, STUDIO

QA_SHEETS_DIR = Path(
    r"C:\Users\ludov\.gemini\antigravity\scratch\oalgocraft-latexcraft-omega\port\mods-src\latexcraft\build\qa_3d_sheets"
)


def audit_global_zero_defect(tex_root: Path) -> list[str]:
    """Exact mirror of GlobalZeroDefectAuditTest.zeroTransparentRgbLeaks + zeroFlatNoisyOrCorruptLabPbr."""
    violations: list[str] = []
    pngs = sorted(tex_root.rglob("*.png"))
    for p in pngs:
        rel = p.relative_to(tex_root).as_posix()
        name = p.name
        arr = np.array(Image.open(p).convert("RGBA"))
        h, w, _ = arr.shape
        if not (name.endswith("_n.png") or name.endswith("_s.png")):
            leaks = int(((arr[..., 3] == 0) & ((arr[..., 0] | arr[..., 1] | arr[..., 2]) != 0)).sum())
            if leaks > 0:
                violations.append(f"{rel}: transparent RGB leaks={leaks}")
            continue

        stem = name[:-6]
        base_path = p.with_name(f"{stem}_base.png")
        if not base_path.is_file():
            base_path = p.with_name(f"{stem}.png")
        if not base_path.is_file():
            violations.append(f"{rel}: orphan PBR map")
            continue
        base_arr = np.array(Image.open(base_path).convert("RGBA"))
        if base_arr.shape[:2] != (h, w):
            violations.append(f"{rel}: dimension mismatch {w}x{h} vs {base_arr.shape[1]}x{base_arr.shape[0]}")
            continue

        if name.endswith("_n.png"):
            r = arr[..., 0].astype(np.float64)
            g = arr[..., 1].astype(np.float64)
            b = arr[..., 2]
            a = arr[..., 3]
            mean_r, mean_g = float(r.mean()), float(g.mean())
            std_r, std_g = float(r.std()), float(g.std())
            min_b, min_a = int(b.min()), int(a.min())
            if std_r < 0.8 and std_g < 0.8:
                violations.append(f"{rel}: flat normal std=({std_r:.2f},{std_g:.2f})")
            if std_r > 16.0 or std_g > 16.0:
                violations.append(f"{rel}: noisy normal std=({std_r:.2f},{std_g:.2f})")
            if not (118.0 <= mean_r <= 137.0 and 118.0 <= mean_g <= 137.0):
                violations.append(f"{rel}: drifted normal mean=({mean_r:.2f},{mean_g:.2f})")
            if min_b < 128:
                violations.append(f"{rel}: AO B-channel < 128 ({min_b})")
            if min_a < 1:
                violations.append(f"{rel}: zero POM alpha")
        else:
            sr = arr[..., 0].astype(np.float64)
            sg = arr[..., 1].astype(np.float64)
            sa = arr[..., 3]
            da = base_arr[..., 3]
            std_r, std_g = float(sr.std()), float(sg.std())
            foil = int(((arr[..., 1] >= 230) & (arr[..., 0] > 210)).sum())
            zero_a = int((sa == 0).sum())
            g255 = int((arr[..., 1] == 255).sum())
            trans_em = int(((da == 0) & (sa < 255)).sum())
            if std_r < 0.5 and std_g < 0.5:
                violations.append(f"{rel}: flat specular std=({std_r:.2f},{std_g:.2f})")
            if foil > 0 or zero_a > 0 or g255 > 0 or trans_em > 0:
                violations.append(f"{rel}: foil={foil} a0={zero_a} g255={g255} transEm={trans_em}")
    return violations


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Repack all 26 Substance Painter exports into hardened LabPBR 1.3 and audit")
    parser.add_argument("--sync-to-mod", action="store_true", default=False, help="Also copy 78 PNGs to mod textures/fbx (only when refined FBXs are installed together!)")
    args = parser.parse_args()

    manifest_path = STUDIO / "painter" / "bake_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    QA_SHEETS_DIR.mkdir(parents=True, exist_ok=True)

    total_repacked = 0
    total_synced = 0
    for prof in ("callie", "zae"):
        staged_dir = STUDIO / "painter" / "staged" / prof
        dest_dir = MOD_TEX_ROOT if prof == "callie" else (MOD_TEX_ROOT / "humanoid_slim")
        if args.sync_to_mod:
            dest_dir.mkdir(parents=True, exist_ok=True)

        for piece in ALL_PIECES:
            mkey = f"{prof}/{piece}"
            entry = manifest["outfits"][mkey]
            mesh_path = Path(entry["mesh_path"])
            exp_dir = STUDIO / "painter" / "exports" / prof / piece
            ts_list = entry["texture_sets"]
            rep = composite_outfit_labpbr(
                fbx_path=mesh_path,
                export_dir=exp_dir,
                out_dir=staged_dir,
                piece_name=piece,
                texture_sets=ts_list,
                size=1024,
            )
            entry["labpbr"] = rep
            total_repacked += 3
            if args.sync_to_mod:
                for suf in ("_base.png", "_n.png", "_s.png"):
                    shutil.copy2(staged_dir / f"{piece}{suf}", dest_dir / f"{piece}{suf}")
                    total_synced += 1
            b = rep["bytes"]
            print(f"[REPACK OK] {mkey:32s} base={b['base']//1024:4d}KB n={b['normal']//1024:4d}KB s={b['specular']//1024:4d}KB", flush=True)

        sheet_studio = STUDIO / "painter" / "previews" / f"{prof}_labpbr_contact_sheet.png"
        render_contact_sheet(
            tex_dir=staged_dir,
            pieces=ALL_PIECES,
            out_path=sheet_studio,
            title=f"LatexCraft Substance 3D Painter 12.1.0 - {prof.upper()} (13/13 Refined LabPBR 1.3)",
            tile=200,
        )
        sheet_qa = QA_SHEETS_DIR / f"substance_{prof}_labpbr_13x4.png"
        shutil.copy2(sheet_studio, sheet_qa)
        print(f"[SHEET] {sheet_studio} -> {sheet_qa}", flush=True)

    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    staged_root = STUDIO / "painter" / "staged"
    violations = audit_global_zero_defect(staged_root)
    print(f"\n=== AUDIT SUMMARY ===", flush=True)
    print(f"Repacked Staged LabPBR PNGs: {total_repacked} / 78 (synced to mod: {total_synced})", flush=True)
    print(f"GlobalZeroDefectAuditTest mirror violations on staged/: {len(violations)}", flush=True)
    for v in violations:
        print("  VIOLATION:", v, flush=True)
    if violations:
        sys.exit(1)
    print("ALL 78/78 STAGED CALLIE + ZAE LABPBR 1.3 TEXTURES PASSED 100% ZERO-DEFECT AUDIT!", flush=True)


if __name__ == "__main__":
    main()
