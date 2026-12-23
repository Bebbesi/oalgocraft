#!/usr/bin/env python3
"""Deterministic resource patcher adding default `textures.particle` to MC 26.4
`builtin/entity` item models that lack a particle texture reference.

MC 26.4's MaterialBaker logs `Missing texture references in model <id>: particle`
for every `builtin/entity` model (and its children) without a `particle` texture.
This patcher adds `"particle": "minecraft:block/stone"` to every `builtin/entity`
model JSON in the target namespace(s) that does not already define one, eliminating
69 client MaterialBaker WARNs across 5 non-tech JARs:

  --target jeg          (jegn-1.8.5+neoforge26.4.jar, namespace `jeg`)
  --target ntgl         (ntgl-26.4-3.1.8.jar, namespace `ntgl`)
  --target mowziesmobs  (mowziesmobs-26.4-1.8.2.jar, namespace `mowziesmobs`)
  --target tacz         (tacz-neoforge-26.4-1.2.0-hotfix2.jar, namespace `tacz`)
  --target adastra      (AdAstra-Suite-26.4.jar, namespace `ad_astra`,
                         preserves v21 + #407)

Idempotent (--check / --apply), deterministic ZIP rewrite preserving timestamps,
order, compression, and ZIP_STORED for nested META-INF/jarjar/*.jar entries.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import tempfile
import zipfile

DEFAULT_PARTICLE = "minecraft:block/stone"
BUILTIN_ENTITY_PARENTS = ("builtin/entity", "minecraft:builtin/entity")

# target -> (namespace, sentinel model path that MUST exist in the JAR)
TARGETS: dict[str, tuple[str, str]] = {
    "jeg": ("jeg", "assets/jeg/models/item/javelin.json"),
    "ntgl": ("ntgl", "assets/ntgl/models/item/gatling.json"),
    "mowziesmobs": ("mowziesmobs", "assets/mowziesmobs/models/item/umvuthana_mask_frame.json"),
    "tacz": ("tacz", "assets/tacz/models/item/modern_kinetic_gun.json"),
    "adastra": ("ad_astra", "assets/ad_astra/models/item/rendered_item.json"),
}


def is_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    up = name.upper()
    return up.endswith(".SF") or up.endswith(".RSA") or up.endswith(".DSA") or up.endswith(".EC")


def patch_model_bytes(raw: bytes) -> bytes | None:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("parent") not in BUILTIN_ENTITY_PARENTS:
        return None
    textures = data.get("textures")
    if isinstance(textures, dict) and isinstance(textures.get("particle"), str) and textures["particle"]:
        return None
    if not isinstance(textures, dict):
        textures = {}
        data["textures"] = textures
    textures["particle"] = DEFAULT_PARTICLE
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".v23_particle_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_sig_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Add default textures.particle to builtin/entity models missing particle references"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod target")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    ns, sentinel = TARGETS[args.target]
    prefix = f"assets/{ns}/models/"
    replacements: dict[str, bytes] = {}
    total_builtin = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if sentinel not in names:
            print(f"ERROR: {jar_path.name} missing sentinel {sentinel} for target {args.target}", file=sys.stderr)
            return 2
        for name in sorted(names):
            if not (name.startswith(prefix) and name.endswith(".json")):
                continue
            raw = zf.read(name)
            try:
                parsed = json.loads(raw.decode("utf-8-sig"))
            except Exception:
                continue
            if isinstance(parsed, dict) and parsed.get("parent") in BUILTIN_ENTITY_PARENTS:
                total_builtin += 1
                patched = patch_model_bytes(raw)
                if patched is not None:
                    replacements[name] = patched

    if total_builtin == 0:
        print(f"ERROR: no builtin/entity models found under {prefix} in {jar_path.name}", file=sys.stderr)
        return 2

    pending = len(replacements)
    if args.check:
        status = f"pending ({pending}/{total_builtin})" if pending else f"up-to-date ({total_builtin}/{total_builtin})"
        print(f"{jar_path.name} [{args.target}]: {status}")
        return 1 if pending else 0

    if not pending:
        print(f"{jar_path.name} [{args.target}]: already up-to-date ({total_builtin}/{total_builtin})")
        return 0

    rewrite_jar_deterministic(jar_path, replacements)
    print(f"{jar_path.name} [{args.target}]: patched {pending}/{total_builtin} builtin/entity model(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
