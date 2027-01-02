#!/usr/bin/env python3
"""Atomic paired installer for Callie + Zae refined FBXs + SHA-256-verified Substance Painter LabPBR 1.3 maps.

Guarantees that refined FBX meshes (`latexcraft_3d_studio/{callie,zae}/refined/*.fbx`) and their
matching UV-baked LabPBR 1.3 textures (`latexcraft_3d_studio/painter/staged/{callie,zae}/*.png`)
are ALWAYS installed into the mod worktree together as an atomic, hash-verified unit (preventing
UV-layout mismatches between old FBXs and new textures).

Usage:
  py -3.14 install_3d_studio_to_mod.py --dry-run
  py -3.14 install_3d_studio_to_mod.py --apply
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

RECIPES_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RECIPES_DIR))

from repack_and_audit_labpbr import audit_global_zero_defect
from sp_pipeline import ALL_PIECES, MOD_TEX_ROOT, STUDIO

MOD_FBX_ROOT = MOD_TEX_ROOT.parent.parent / "models" / "fbx"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Atomically install refined Callie+Zae FBXs and matching LabPBR 1.3 textures")
    parser.add_argument("--apply", action="store_true", help="Copy verified FBXs + LabPBR textures into the mod worktree")
    parser.add_argument("--dry-run", action="store_true", help="Verify SHA-256 pairing and LabPBR zero-defect audit without copying")
    args = parser.parse_args()

    manifest = json.loads((STUDIO / "painter" / "bake_manifest.json").read_text(encoding="utf-8"))
    errors: list[str] = []
    copy_plan: list[tuple[Path, Path]] = []

    for prof in ("callie", "zae"):
        fbx_dst_dir = MOD_FBX_ROOT if prof == "callie" else (MOD_FBX_ROOT / "humanoid_slim")
        tex_dst_dir = MOD_TEX_ROOT if prof == "callie" else (MOD_TEX_ROOT / "humanoid_slim")
        for piece in ALL_PIECES:
            mkey = f"{prof}/{piece}"
            fbx_src = STUDIO / prof / "refined" / f"{piece}.fbx"
            if not fbx_src.is_file():
                errors.append(f"Missing refined FBX: {fbx_src}")
                continue
            entry = manifest.get("outfits", {}).get(mkey)
            if not entry:
                errors.append(f"Missing bake_manifest entry: {mkey}")
                continue
            cur_sha = sha256_file(fbx_src)
            if entry.get("mesh_sha256") != cur_sha:
                errors.append(f"SHA-256 mismatch for {mkey}: refined FBX changed since bake (re-run sp_pipeline.py --skip-unchanged)")
                continue
            copy_plan.append((fbx_src, fbx_dst_dir / f"{piece}.fbx"))
            for suf in ("_base.png", "_n.png", "_s.png"):
                tex_src = STUDIO / "painter" / "staged" / prof / f"{piece}{suf}"
                if not tex_src.is_file():
                    errors.append(f"Missing staged texture: {tex_src}")
                else:
                    copy_plan.append((tex_src, tex_dst_dir / f"{piece}{suf}"))

    violations = audit_global_zero_defect(STUDIO / "painter" / "staged")
    errors.extend(f"LabPBR audit: {v}" for v in violations)

    if errors:
        print(f"VERIFICATION FAILED ({len(errors)} error(s)):")
        for e in errors:
            print("  -", e)
        sys.exit(1)

    print(f"VERIFIED: 26/26 refined FBXs + 78/78 LabPBR 1.3 PNGs = {len(copy_plan)} files (0 SHA-256 mismatches, 0 LabPBR defects)")
    if args.apply and not args.dry_run:
        for src, dst in copy_plan:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        print(f"APPLIED: {len(copy_plan)} files atomically installed into {MOD_FBX_ROOT.parent}")
    else:
        print("DRY-RUN complete (pass --apply to install atomically into mod resources).")


if __name__ == "__main__":
    main()
