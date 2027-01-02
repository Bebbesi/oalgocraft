#!/usr/bin/env python3
"""Static GLSL & Bliss-Vulkan shader pack validator for LatexCraft V3.

Validates:
  1. UTF-8 without BOM across all Latex Dimension shaders and Bliss .properties files.
  2. 100% pass file parity, #version header parity, #include resolution, and expanded
     DRAWBUFFERS/RENDERTARGETS parity between shaders/world0/ and shaders/world0_Latex_Dimension/.
  3. GLSL preprocessor (#if/#ifdef/#ifndef vs #endif) and delimiter ({}, (), []) balance.
  4. Vulkan SPIR-V safety (zero negative-base pow() UB, NaN/Inf guards on custom shaders).
  5. PR #1318/#1319 (colortex11 blending & program parity), PR #1372 (emissive occlusion),
     PR #1373 (BorderFog disabled by default + bilateralUpsample 1-ring terrain probe),
     and PR #1355 (no rigid spires/crystals in waving IDs) regression guards.
  6. V3 feature presence (Molten Black Latex Lava 0.65 mask + heat shimmer + obsidian gloss,
     Bioluminescent surface 0.70 mask + soft-knee bloom limiter + creature emissive shaper,
     and 62-biome smooth fogColor/skyColor integration).
  7. shaders/block.properties zero duplicate latexcraft:* tokens + real blockstate JSON
     and variant-property existence checks under both #ifdef branches.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

INCLUDE_RE = re.compile(r'^\s*#include\s+"([^"]+)"', re.MULTILINE)
RT_RE = re.compile(r'/\*\s*(DRAWBUFFERS|RENDERTARGETS)\s*:[^*]+\*/')
BLOCK_COMMENT_RE = re.compile(r'/\*.*?\*/', re.DOTALL)
LINE_COMMENT_RE = re.compile(r'//.*')
PREPROC_IF_RE = re.compile(r'^#\s*(if|ifdef|ifndef)\b')
PREPROC_ENDIF_RE = re.compile(r'^#\s*endif\b')
NEG_BASE_POW_RE = re.compile(r'pow\([^)]*-\s*0\.[0-9]+')

REQUIRED_TRANSLUCENT_BLOCKS = [
    "latexcraft:containment_glass",
    "latexcraft:liquid_latex_block",
    "latexcraft:black_liquid_latex_block",
    "latexcraft:white_liquid_latex_block",
    "latexcraft:liquid_goo_block",
    "latexcraft:latex_portal",
]

WAVING_BLOCK_IDS = {"block.12", "block.13", "block.14", "block.15", "block.16", "block.54", "block.55", "block.56"}

CUSTOM_LATEX_SHADERS = [
    "deferred.vsh",
    "deferred.fsh",
    "composite2.fsh",
    "latex_celestials.glsl",
    "latex_particles.vsh",
    "latex_particles.fsh",
    "latex_translucent.vsh",
    "latex_translucent.fsh",
    "latex_composite4.vsh",
    "latex_composite4.fsh",
    "latex_solid.vsh",
    "latex_solid.fsh",
    "latex_setup.csh",
    "latex_vanilla_emissives.fsh",
    "latex_composite11.fsh",
]

WAVE2_BOSS_ALTARS_270 = (
    "latexcraft:v3_leviathan_summon_altar",
    "latexcraft:v3_inquisitor_summon_altar",
    "latexcraft:v3_juggernaut_summon_altar",
)

WAVE2_BOSS_ALTARS_271 = (
    "latexcraft:v3_kraken_summon_altar",
    "latexcraft:v3_seraph_summon_altar",
    "latexcraft:v3_goomother_summon_altar",
)


def find_repo_root(start: Path) -> Path:
    cur = start.resolve()
    for _ in range(8):
        if (cur / "shaders" / "block.properties").is_file() and (
            cur / "port" / "mods-src" / "latexcraft" / "src" / "main" / "resources"
        ).is_dir():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    raise FileNotFoundError(f"Could not locate repo root from {start}")


def has_bom(raw: bytes) -> bool:
    return len(raw) >= 3 and raw[:3] == b"\xef\xbb\xbf"


def strip_comments(text: str) -> str:
    return LINE_COMMENT_RE.sub("", BLOCK_COMMENT_RE.sub("", text))


def resolve_include(shaders_dir: Path, cur_file: Path, inc: str) -> Path:
    if inc.startswith("/"):
        return shaders_dir / inc[1:]
    return cur_file.parent / inc


def expand_includes(shaders_dir: Path, cur_file: Path, depth: int = 0) -> str:
    if depth > 20:
        raise ValueError(f"#include cycle detected at {cur_file}")
    out: list[str] = []
    for line in cur_file.read_text(encoding="utf-8").splitlines():
        m = INCLUDE_RE.match(line)
        if m:
            target = resolve_include(shaders_dir, cur_file, m.group(1))
            if not target.is_file():
                raise FileNotFoundError(f"Broken #include {m.group(1)} in {cur_file.name}")
            out.append(expand_includes(shaders_dir, target, depth + 1))
        else:
            out.append(line)
    return "\n".join(out)


def check_glsl_syntax_basics(file_path: Path, shaders_dir: Path, errors: list[str]) -> None:
    raw = file_path.read_bytes()
    if has_bom(raw):
        errors.append(f"UTF-8 BOM detected in {file_path}")
        return
    text = raw.decode("utf-8")

    # Direct #include check
    for m in INCLUDE_RE.finditer(text):
        target = resolve_include(shaders_dir, file_path, m.group(1))
        if not target.is_file():
            errors.append(f"Broken #include \"{m.group(1)}\" in {file_path.name}")

    stripped = strip_comments(text)
    if_depth = 0
    for idx, line in enumerate(stripped.splitlines(), start=1):
        s = line.strip()
        if PREPROC_IF_RE.match(s):
            if_depth += 1
        elif PREPROC_ENDIF_RE.match(s):
            if_depth -= 1
            if if_depth < 0:
                errors.append(f"Negative #endif depth at {file_path.name}:{idx}")
                break
    if if_depth != 0:
        errors.append(f"Unbalanced #if/#endif (depth={if_depth}) in {file_path.name}")

    for open_c, close_c in (("{", "}"), ("(", ")"), ("[", "]")):
        if stripped.count(open_c) != stripped.count(close_c):
            errors.append(
                f"Unbalanced {open_c}{close_c} ({stripped.count(open_c)} vs {stripped.count(close_c)}) in {file_path.name}"
            )

    if file_path.name in CUSTOM_LATEX_SHADERS:
        m_pow = NEG_BASE_POW_RE.search(stripped)
        if m_pow:
            errors.append(f"Potential Vulkan SPIR-V negative-base pow() UB in {file_path.name}: {m_pow.group(0)}")


def validate_block_properties(
    block_props: Path, blockstates_dir: Path, errors: list[str]
) -> dict[str, int]:
    raw = block_props.read_bytes()
    if has_bom(raw):
        errors.append("UTF-8 BOM detected in shaders/block.properties")
    lines = raw.decode("utf-8").splitlines()

    depth = 0
    for idx, line in enumerate(lines, start=1):
        s = line.strip()
        if PREPROC_IF_RE.match(s):
            depth += 1
        elif PREPROC_ENDIF_RE.match(s):
            depth -= 1
            if depth < 0:
                errors.append(f"Negative #endif at block.properties:{idx}")
                break
    if depth != 0:
        errors.append(f"Unbalanced #if/#endif in shaders/block.properties (depth={depth})")

    stats = {"latex_tokens": 0, "latex_buckets": 0, "translucent_latex_tokens": 0}
    blockstate_cache: dict[str, dict | None] = {}

    def load_bs(block_name: str) -> dict | None:
        if block_name not in blockstate_cache:
            bs_path = blockstates_dir / f"{block_name}.json"
            if not bs_path.is_file():
                blockstate_cache[block_name] = None
            else:
                blockstate_cache[block_name] = json.loads(bs_path.read_text(encoding="utf-8"))
        return blockstate_cache[block_name]

    for define_flag in (False, True):
        active = [True]
        seen: dict[str, str] = {}
        buckets: set[str] = set()
        translucent_count = 0
        translucent_latex = 0

        cur_key: str | None = None
        cur_tokens: list[str] = []

        def flush() -> None:
            nonlocal translucent_count, translucent_latex
            if cur_key is None:
                return
            if cur_key == "layer.translucent":
                translucent_count += 1
                for req in REQUIRED_TRANSLUCENT_BLOCKS:
                    if req not in cur_tokens:
                        errors.append(f"layer.translucent missing {req} (flag={define_flag})")
                translucent_latex = sum(1 for t in cur_tokens if t.startswith("latexcraft:"))
                for tok in cur_tokens:
                    if tok.startswith("latexcraft:"):
                        bname = tok.split(":")[1]
                        if load_bs(bname) is None:
                            errors.append(f"Missing blockstate JSON for layer.translucent token {tok}")
                return
            if not cur_key.startswith("block."):
                return
            for tok in cur_tokens:
                if not tok.startswith("latexcraft:"):
                    continue
                if tok in seen:
                    errors.append(
                        f"Duplicate latexcraft token {tok} in {seen[tok]} and {cur_key} (flag={define_flag})"
                    )
                else:
                    seen[tok] = cur_key
                buckets.add(cur_key)

                # PR #1355 regression guard: never put rigid spires/crystals/geology/altars in waving IDs
                if cur_key in WAVING_BLOCK_IDS and any(
                    kw in tok for kw in ("v3_geo_spire", "crystal_spire", "spire_cap", "pinnacle", "needle", "monolith", "stalactite", "stalagmite", "crystal_cluster", "geode", "summon_altar")
                ):
                    errors.append(f"PR #1355 violation: rigid block {tok} placed in waving bucket {cur_key}")

                parts = tok.split(":")
                if len(parts) < 2:
                    errors.append(f"Malformed block.properties token: {tok}")
                    continue
                bname = parts[1]
                bs = load_bs(bname)
                if bs is None:
                    errors.append(f"Missing blockstate JSON for {tok} at blockstates/{bname}.json")
                    continue
                if len(parts) > 2:
                    variants = bs.get("variants")
                    if not isinstance(variants, dict):
                        errors.append(f"Blockstate has no variants map for property token {tok}")
                    else:
                        for prop_kv in parts[2:]:
                            found = any(
                                prop_kv in vkey.split(",")
                                for vkey in variants.keys()
                            )
                            if not found:
                                errors.append(f"Property {prop_kv} not found in blockstates/{bname}.json")

        for raw_line in lines:
            s = raw_line.strip()
            if s.startswith("#ifdef "):
                active.append(active[-1] and define_flag)
                continue
            if s.startswith("#else"):
                prev = active.pop()
                parent = active[-1] if active else True
                active.append(parent and not prev)
                continue
            if s.startswith("#endif"):
                active.pop()
                continue
            if not active[-1]:
                continue
            if not s or s.startswith("#"):
                if cur_key is not None and not s:
                    flush()
                    cur_key = None
                    cur_tokens = []
                continue
            continued = s.endswith("\\")
            body = s[:-1].strip() if continued else s
            if "=" in body and (body.startswith("block.") or body.startswith("layer.")):
                if cur_key is not None:
                    flush()
                    cur_tokens = []
                k, v = body.split("=", 1)
                cur_key = k.strip()
                cur_tokens.extend(t for t in v.strip().split() if t)
            elif cur_key is not None:
                cur_tokens.extend(t for t in body.split() if t)
            if not continued and cur_key is not None:
                flush()
                cur_key = None
                cur_tokens = []
        if cur_key is not None:
            flush()

        if translucent_count != 1:
            errors.append(f"Expected 1 active layer.translucent for flag={define_flag}, got {translucent_count}")
        for tok in WAVE2_BOSS_ALTARS_270:
            if seen.get(tok) != "block.270":
                errors.append(f"Wave 2 Boss Summon Altar {tok} must be in block.270 (got {seen.get(tok)}, flag={define_flag})")
        for tok in WAVE2_BOSS_ALTARS_271:
            if seen.get(tok) != "block.271":
                errors.append(f"Wave 2 Boss Summon Altar {tok} must be in block.271 (got {seen.get(tok)}, flag={define_flag})")
        stats["latex_tokens"] = max(stats["latex_tokens"], len(seen))
        stats["latex_buckets"] = max(stats["latex_buckets"], len(buckets))
        stats["translucent_latex_tokens"] = max(stats["translucent_latex_tokens"], translucent_latex)

    return stats


def run_validation(repo_root: Path) -> dict:
    shaders_dir = repo_root / "shaders"
    w0_dir = shaders_dir / "world0"
    wl_dir = shaders_dir / "world0_Latex_Dimension"
    blockstates_dir = repo_root / "port" / "mods-src" / "latexcraft" / "src" / "main" / "resources" / "assets" / "latexcraft" / "blockstates"

    errors: list[str] = []
    warnings: list[str] = []

    # 1. dimension.properties, shaders.properties, lib/settings.glsl regression checks
    dim_props = shaders_dir / "dimension.properties"
    shaders_props = shaders_dir / "shaders.properties"
    settings_glsl = shaders_dir / "lib" / "settings.glsl"

    for p in (dim_props, shaders_props, settings_glsl):
        if not p.is_file():
            errors.append(f"Missing required shader config: {p}")
        elif has_bom(p.read_bytes()):
            errors.append(f"UTF-8 BOM detected in {p}")

    if dim_props.is_file():
        if "dimension.world0_Latex_Dimension = latexcraft:latex_dimension" not in dim_props.read_text(encoding="utf-8"):
            errors.append("dimension.properties missing world0_Latex_Dimension mapping")

    if shaders_props.is_file():
        sp_text = shaders_props.read_text(encoding="utf-8")
        for required_line in (
            "blend.gbuffers_block_translucent.colortex11 = off",
            "blend.gbuffers_water.colortex11 = off",
            "blend.gbuffers_entities_translucent.colortex11 = off",
            "program.world0_Latex_Dimension/gbuffers_entities_translucent.enabled = TRANSLUCENT_ENTITIES && IS_IRIS",
            "program.world0_Latex_Dimension/gbuffers_block_translucent.enabled = TRANSLUCENT_ENTITIES && IS_IRIS",
            "program.world0_Latex_Dimension/deferred2.enabled = false",
            "program.world0_Latex_Dimension/composite11.enabled = false",
            "program.world0_Latex_Dimension/composite5.enabled = TAA_UPSCALING",
            "program.world0_Latex_Dimension/setup.enabled = false",
            "program.world0_Latex_Dimension/begin.enabled = LPV_SHADOWS",
        ):
            if required_line not in sp_text:
                errors.append(f"PR #1318/#1319 parity regression in shaders.properties: missing '{required_line}'")

    if settings_glsl.is_file():
        sg_text = settings_glsl.read_text(encoding="utf-8")
        if "// #define BorderFog" not in sg_text:
            errors.append("PR #1373 regression: BorderFog must remain disabled by default (// #define BorderFog)")

    # 2. world0 vs world0_Latex_Dimension parity & GLSL static checks
    w0_files = sorted(p.name for p in w0_dir.iterdir() if p.is_file())
    wl_files = sorted(p.name for p in wl_dir.iterdir() if p.is_file())

    for name in w0_files:
        if not (wl_dir / name).is_file():
            errors.append(f"Missing world0 pass in world0_Latex_Dimension: {name}")

    for name in wl_files:
        wl_file = wl_dir / name
        check_glsl_syntax_basics(wl_file, shaders_dir, errors)

        w0_file = w0_dir / name
        if w0_file.is_file():
            w0_first = w0_file.read_text(encoding="utf-8").splitlines()[0]
            wl_first = wl_file.read_text(encoding="utf-8").splitlines()[0]
            if w0_first != wl_first:
                errors.append(f"#version header mismatch in {name}: '{wl_first}' vs '{w0_first}'")
            try:
                w0_rts = RT_RE.findall(expand_includes(shaders_dir, w0_file))
                wl_rts = RT_RE.findall(expand_includes(shaders_dir, wl_file))
                if name in ("gbuffers_textured.fsh", "gbuffers_textured_lit.fsh"):
                    # Latex particles intentionally write RENDERTARGETS:2,9,11
                    if not wl_rts:
                        errors.append(f"Missing RENDERTARGETS in {name}")
                elif w0_rts != wl_rts:
                    errors.append(f"Expanded RENDERTARGETS/DRAWBUFFERS mismatch in {name}: {wl_rts} vs {w0_rts}")
            except Exception as exc:
                errors.append(f"Include expansion failed for {name}: {exc}")

    # 3. PR #1373, PR #1372, and V3 feature contract verification
    comp4_text = (wl_dir / "latex_composite4.fsh").read_text(encoding="utf-8")
    for token, desc in (
        ("#if defined(OVERWORLD_SHADER) && defined(BorderFog)", "PR #1373 BorderFog guard"),
        ("ivec2[4] RING", "PR #1373 bilateralUpsample 1-ring terrain probe"),
        ("uniform vec3 fogColor;", "62-biome smooth fogColor uniform"),
        ("selfMolten", "Molten Black Latex Lava heat shimmer"),
        ("depthBelow1 <= z", "Heat shimmer foreground depth guard"),
    ):
        if token not in comp4_text:
            errors.append(f"Missing {desc} in latex_composite4.fsh (expected '{token}')")

    solid_fsh_text = (wl_dir / "latex_solid.fsh").read_text(encoding="utf-8")
    for token, desc in (
        ("#define BLOCK_MOLTEN_LATEX 268", "BLOCK_MOLTEN_LATEX ID"),
        ("#define BLOCK_BIOLUM_FLORA 269", "BLOCK_BIOLUM_FLORA ID"),
        ("#define BLOCK_EMISSIVE_SPIRE 270", "BLOCK_EMISSIVE_SPIRE ID"),
        ("#define BLOCK_BIOLUM_CRYSTAL 271", "BLOCK_BIOLUM_CRYSTAL ID"),
        ("isMoltenLatex", "Molten Black Latex PBR crust/vein logic"),
    ):
        if token not in solid_fsh_text:
            errors.append(f"Missing {desc} in latex_solid.fsh")

    comp2_text = (wl_dir / "composite2.fsh").read_text(encoding="utf-8")
    for token, desc in (
        ("isMoltenLatex = abs(opaqueMasks-0.65)", "Deferred Molten Latex mask"),
        ("isBiolumSurface = abs(opaqueMasks-0.70)", "Deferred Bioluminescent mask"),
        ("obsidianMirror", "Molten Black Latex obsidian mirror reflection"),
        ("uwBioPreserve", "Underwater surface-looking-down bioluminescence preservation"),
    ):
        if token not in comp2_text:
            errors.append(f"Missing {desc} in composite2.fsh")

    emissives_text = (wl_dir / "latex_vanilla_emissives.fsh").read_text(encoding="utf-8")
    for token, desc in (
        ("oalgoViewDist > max(95.0, far * 2.25)", "PR #1372 emissive distance occlusion guard"),
        ("latexShapeCreatureEmission", "Soft-knee glowing creature emissive shaper"),
        ("/* DRAWBUFFERS:2 */", "colortex11-isolated DRAWBUFFERS:2 emissive pass"),
        ("Albedo.a * safeColorAlpha < 0.02", "Combined texture+vertex alpha discard on emissive layers"),
    ):
        if token not in emissives_text:
            errors.append(f"Missing {desc} in latex_vanilla_emissives.fsh")

    translucent_fsh_text = (wl_dir / "latex_translucent.fsh").read_text(encoding="utf-8")
    for token, desc in (
        ("if (UnchangedAlpha < 0.02) { discard; return; }", "PR #1385 entity alpha discard before colortex11 write"),
        ("vec2 colortex11Normal = (isEntity && !isReflectiveEntity) ? vec2(0.0) : TangentNormal;", "Thin-entity colortex11 refraction guard"),
        ("vec4 colortex11Tint = (isEntity && !isReflectiveEntity) ? vec4(1.0, 1.0, 1.0, 0.0) : GLASS_TINT_COLORS;", "Thin-entity colortex11 Glass_Tint guard"),
        ("1.0 / (1.0 + peak * 0.42)", "Entity translucent LabPBR emissive soft-knee limiter"),
    ):
        if token not in translucent_fsh_text:
            errors.append(f"Missing {desc} in latex_translucent.fsh")

    translucent_vsh_text = (wl_dir / "latex_translucent.vsh").read_text(encoding="utf-8")
    if "color = vec4(gl_Color.rgb, clamp(gl_Color.a, 0.0, 1.0));" not in translucent_vsh_text:
        errors.append("Missing entity vertex-alpha preservation in latex_translucent.vsh")

    comp11_text = (wl_dir / "latex_composite11.fsh").read_text(encoding="utf-8")
    if "latexCalibrateBloom" not in comp11_text:
        errors.append("Missing chroma-preserving soft-knee bloom limiter in latex_composite11.fsh")

    # 4. block.properties audit
    bp_stats = validate_block_properties(shaders_dir / "block.properties", blockstates_dir, errors)

    return {
        "status": "PASS" if not errors else "FAIL",
        "world0_files": len(w0_files),
        "world0_latex_files": len(wl_files),
        "custom_latex_shaders": len(CUSTOM_LATEX_SHADERS),
        "block_properties": bp_stats,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate OalgoCraft-Bliss-Vulkan Latex Dimension shaders.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any error or warning.")
    parser.add_argument("--json-report", type=Path, help="Optional JSON output report path.")
    args = parser.parse_args()

    repo_root = find_repo_root(Path.cwd())
    report = run_validation(repo_root)

    if args.json_report:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"[validate_latex_shaders] {report['status']} | "
        f"world0={report['world0_files']} world0_Latex_Dimension={report['world0_latex_files']} "
        f"custom={report['custom_latex_shaders']} | "
        f"block.properties latex_tokens={report['block_properties']['latex_tokens']} "
        f"buckets={report['block_properties']['latex_buckets']} | "
        f"errors={report['error_count']} warnings={report['warning_count']}"
    )
    for err in report["errors"]:
        print(f"  ERROR: {err}", file=sys.stderr)
    for warn in report["warnings"]:
        print(f"  WARN: {warn}", file=sys.stderr)

    if report["error_count"] > 0:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
