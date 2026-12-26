#!/usr/bin/env python3
"""Strict validator for OalgoCraft's 16 GuideME Age books (age_01..age_16).

Checks:
  1. All 16 descriptors kubejs/assets/oalgocraft/guideme_guides/age_NN.json match DataDrivenGuide +
     GuideItemSettings schema, valid custom_colors hex values, and point to existing model/item/PNG/lang assets.
  2. Recovery recipes in kubejs/server_scripts/oalgocraft_age_books.js cover all 16 Ages, use valid
     items/tags, produce guideme:guide with guideme:guide_id = oalgocraft:age_NN, and have zero collisions.
  3. All 16 guide directories kubejs/assets/oalgocraft/guides/oalgocraft/age_NN/ contain index.md +
     _it_it/index.md, 1:1 EN <-> _it_it mirror, valid lowercase Identifier paths, valid YAML frontmatter,
     acyclic reachable navigation.parent tree, valid relative links/images, only allowed GuideME MDX/XML tags,
     all <ItemImage>/<ItemLink>/<ItemIcon>/<RecipeFor>/<RecipesFor>/item_ids in the pack registry
     (and <BlockImage> in blocks.txt, <Recipe> in recipes.tsv), and 100% coverage of every mandatory quest
     in quests/content/age_01..16.json.

Usage:
  py scripts/check_age_books.py [--allow-missing-pages] [--ages 1,2,3] [--quiet]
"""
from __future__ import annotations

import argparse
import json
import lzma
import re
import struct
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "kubejs" / "assets" / "oalgocraft"
GUIDE_DEF_DIR = ASSETS_DIR / "guideme_guides"
GUIDES_ROOT = ASSETS_DIR / "guides" / "oalgocraft"
LANG_EN = ASSETS_DIR / "lang" / "en_us.json"
LANG_IT = ASSETS_DIR / "lang" / "it_it.json"
QUEST_DIR = ROOT / "quests" / "content"
RECIPES_JS = ROOT / "kubejs" / "server_scripts" / "oalgocraft_age_books.js"
GEAR_RECIPES_JS = ROOT / "kubejs" / "server_scripts" / "oalgocraft_gear_recipes.js"
GEAR_SPEC = ROOT / "scripts" / "gear_spec.json"
REG = ROOT / "_build" / "registry"
CI_REG = ROOT / "ci" / "registry"

ID_RE = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")
REL_PATH_RE = re.compile(r"^[a-z0-9_./-]+$")
HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")

# Bytecode-verified tag whitelist from AE2-Suite-26.4.jar (guideme.* compilers) + safe inline HTML.
GUIDEME_TAGS = {
    "ItemImage", "ItemLink", "ItemGrid", "ItemIcon",
    "Recipe", "RecipeFor", "RecipesFor",
    "BlockImage", "GameScene",
    "SubPages", "CategoryIndex", "FloatingImage",
    "Row", "Column", "OptionalSection", "Color", "KeyBind", "CommandLink", "PlayerName",
    # GameScene child elements & annotations
    "Block", "Entity", "ImportStructure", "IsometricCamera", "RemoveBlocks",
    "BlockAnnotation", "BlockAnnotationTemplate", "BoxAnnotation", "DiamondAnnotation", "LineAnnotation",
    # Standard HTML/MDX tags supported by GuideME PageCompiler
    "a", "br", "b", "i", "em", "strong", "code", "span", "div", "p", "sup", "sub",
}
ITEM_ID_TAGS = {"ItemImage", "ItemLink", "ItemIcon", "RecipeFor", "RecipesFor"}
TAG_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9_]*)([^>]*?)(/?)>")
ATTR_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
QUOTED_BOOL_RE = re.compile(r'\b([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(?:"(true|false)"|\'(true|false)\')', re.I)
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")

AGE_KEYS = [
    "primitive", "stone", "copper", "bronze", "iron", "medieval", "renaissance", "industrial",
    "electrical", "atomic", "futuristic", "cosmic", "divine", "dimensional", "oblivion", "singularity",
]
ATTUNEMENT_AGES = (7, 9, 13, 14, 15, 16)


def load_lines(name: str) -> list[str]:
    plain = REG / name
    if plain.is_file():
        return plain.read_text(encoding="utf-8", errors="replace").splitlines()
    packed = CI_REG / f"{name}.xz"
    if packed.is_file():
        with lzma.open(packed, "rt", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    return []


def load_registry() -> tuple[set[str], set[str], set[str], set[str]]:
    """Return (items, blocks, recipes, tags) from _build/registry or ci/registry + contract KubeJS items."""
    items = {l.strip() for l in load_lines("items.txt") if l.strip()}
    blocks = {l.strip() for l in load_lines("blocks.txt") if l.strip()}
    recipes: set[str] = set()
    for i, line in enumerate(load_lines("recipes.tsv")):
        if i == 0 or not line.strip():
            continue
        recipes.add(line.split("\t", 1)[0].strip())
    tags: set[str] = set()
    for i, line in enumerate(load_lines("item_tags.tsv")):
        if i == 0 or not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            for t in parts[1].split(","):
                t = t.strip().lstrip("#")
                if t:
                    tags.add(t)

    # Include contract KubeJS items not yet present in older snapshots.
    if GEAR_SPEC.is_file():
        spec = json.loads(GEAR_SPEC.read_text(encoding="utf-8"))
        items.update(spec.keys())
    for k in AGE_KEYS:
        items.add(f"oalgocraft:relic_{k}")
    for a in ATTUNEMENT_AGES:
        items.add(f"oalgocraft:attunement_age{a:02d}")
    items.add("oalgocraft:age_guide")
    items.add("oalgocraft:singularity_catalyst")
    # Tag aliases confirmed in pack jars via oalgocraft_gear_recipes.js.
    tags.update({"c:ingots/copper", "c:ingots/bronze", "c:ingots/steel", "c:ingots/lead", "c:ingots/uranium"})
    return items, blocks, recipes, tags


def png_size(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def strip_code(text: str) -> str:
    """Remove fenced code blocks and inline code spans while preserving newlines."""
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", "", text)
    return text


def unquote(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        return val[1:-1]
    return val


def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, str, str | None]:
    """Minimal strict YAML frontmatter parser for GuideME's navigation + item_ids keys."""
    if not text.startswith("---"):
        return None, text, None
    lines = text.splitlines()
    if lines[0].strip() != "---":
        return None, text, None
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return None, text, "unclosed YAML frontmatter (missing closing '---')"

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1:])
    result: dict[str, Any] = {}
    section: str | None = None

    for ln_no, raw in enumerate(fm_lines, start=2):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw[:len(raw) - len(raw.lstrip())]:
            return None, body, f"frontmatter line {ln_no}: tab in indentation"
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()

        if indent == 0:
            section = None
            if ":" not in stripped:
                return None, body, f"frontmatter line {ln_no}: expected 'key: value'"
            k, v = stripped.split(":", 1)
            k, v = k.strip(), v.strip()
            if k == "navigation":
                if v:
                    return None, body, f"frontmatter line {ln_no}: 'navigation' must be a map"
                result["navigation"] = {}
                section = "navigation"
            elif k == "item_ids":
                if v.startswith("[") and v.endswith("]"):
                    inner = v[1:-1].strip()
                    result["item_ids"] = [unquote(x) for x in inner.split(",") if x.strip()] if inner else []
                elif v:
                    return None, body, f"frontmatter line {ln_no}: 'item_ids' must be a list"
                else:
                    result["item_ids"] = []
                    section = "item_ids"
            else:
                result[k] = unquote(v) if v else None
        elif section == "navigation":
            if stripped.startswith("- "):
                return None, body, f"frontmatter line {ln_no}: unexpected list item inside 'navigation'"
            if ":" not in stripped:
                return None, body, f"frontmatter line {ln_no}: expected 'key: value' inside 'navigation'"
            k, v = stripped.split(":", 1)
            k, v = k.strip(), v.strip()
            if indent >= 4 and k and "icon_components" in result["navigation"]:
                if isinstance(result["navigation"]["icon_components"], dict):
                    result["navigation"]["icon_components"][k] = unquote(v)
                continue
            if k == "icon_components":
                result["navigation"]["icon_components"] = {} if (not v or v == "{}") else unquote(v)
            elif k in ("position", "max_depth"):
                if not re.fullmatch(r"-?\d+", v):
                    return None, body, f"frontmatter line {ln_no}: '{k}' must be an integer, got {v!r}"
                result["navigation"][k] = int(v)
            else:
                result["navigation"][k] = unquote(v)
        elif section == "item_ids":
            if not stripped.startswith("- "):
                return None, body, f"frontmatter line {ln_no}: expected '- item_id' under 'item_ids'"
            item = unquote(stripped[2:])
            result["item_ids"].append(item)
    return result, body, None


def resolve_page_ref(ref: str) -> str:
    if ":" in ref:
        _ns, ref = ref.split(":", 1)
    return ref.lstrip("/")


def check_descriptor(nn: str, en_lang: dict[str, str], it_lang: dict[str, str], errors: list[str]) -> None:
    path = GUIDE_DEF_DIR / f"age_{nn}.json"
    rel = path.relative_to(ROOT).as_posix()
    if not path.is_file():
        errors.append(f"descriptor missing: {rel}")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        errors.append(f"{rel}: invalid JSON: {exc}")
        return
    if not isinstance(data, dict):
        errors.append(f"{rel}: root must be an object")
        return
    allowed_top = {"item_settings", "default_language", "custom_colors"}
    unknown = set(data) - allowed_top
    if unknown:
        errors.append(f"{rel}: unknown top-level key(s): {sorted(unknown)}")
    dl = data.get("default_language", "en_us")
    if not isinstance(dl, str) or not dl:
        errors.append(f"{rel}: default_language must be a non-empty string")

    iset = data.get("item_settings")
    if not isinstance(iset, dict):
        errors.append(f"{rel}: missing item_settings object")
        return
    allowed_is = {"display_name", "tooltip_lines", "model"}
    unknown_is = set(iset) - allowed_is
    if unknown_is:
        errors.append(f"{rel}: unknown item_settings key(s): {sorted(unknown_is)}")

    dn = iset.get("display_name")
    if isinstance(dn, dict) and "translate" in dn:
        key = dn["translate"]
        if key not in en_lang:
            errors.append(f"{rel}: missing en_us lang key {key!r}")
        if key not in it_lang:
            errors.append(f"{rel}: missing it_it lang key {key!r}")
    elif not isinstance(dn, (str, dict)):
        errors.append(f"{rel}: item_settings.display_name must be a text component")

    tips = iset.get("tooltip_lines", [])
    if not isinstance(tips, list):
        errors.append(f"{rel}: item_settings.tooltip_lines must be a list")
    else:
        for tip in tips:
            if isinstance(tip, dict) and "translate" in tip:
                key = tip["translate"]
                if key not in en_lang:
                    errors.append(f"{rel}: missing en_us lang key {key!r}")
                if key not in it_lang:
                    errors.append(f"{rel}: missing it_it lang key {key!r}")

    model = iset.get("model")
    if not isinstance(model, str) or not ID_RE.match(model):
        errors.append(f"{rel}: invalid item_settings.model: {model!r}")
    else:
        ns, mpath = model.split(":", 1)
        mfile = ROOT / "kubejs" / "assets" / ns / "models" / f"{mpath}.json"
        if not mfile.is_file():
            errors.append(f"{rel}: referenced model missing: {mfile.relative_to(ROOT).as_posix()}")
        else:
            mdata = json.loads(mfile.read_text(encoding="utf-8"))
            layer0 = (mdata.get("textures") or {}).get("layer0")
            if not layer0 or ":" not in layer0:
                errors.append(f"{mfile.relative_to(ROOT).as_posix()}: missing textures.layer0")
            else:
                tns, tpath = layer0.split(":", 1)
                png = ROOT / "kubejs" / "assets" / tns / "textures" / f"{tpath}.png"
                if not png.is_file():
                    errors.append(f"{rel}: missing icon texture {png.relative_to(ROOT).as_posix()}")
                else:
                    sz = png_size(png)
                    if sz != (16, 16):
                        errors.append(f"{png.relative_to(ROOT).as_posix()}: size {sz}, expected (16, 16)")

    item_def = ASSETS_DIR / "items" / f"age_book_{nn}.json"
    if not item_def.is_file():
        errors.append(f"client item definition missing: {item_def.relative_to(ROOT).as_posix()}")

    cc = data.get("custom_colors", {})
    if not isinstance(cc, dict):
        errors.append(f"{rel}: custom_colors must be a map")
    else:
        for cid, entry in cc.items():
            if not ID_RE.match(cid):
                errors.append(f"{rel}: invalid custom_colors id {cid!r}")
            if not isinstance(entry, dict) or set(entry) != {"light_mode", "dark_mode"}:
                errors.append(f"{rel}: custom_colors[{cid!r}] must have light_mode and dark_mode")
                continue
            for mode in ("light_mode", "dark_mode"):
                val = entry[mode]
                if not isinstance(val, str) or not HEX_COLOR_RE.match(val):
                    errors.append(f"{rel}: custom_colors[{cid!r}].{mode} invalid hex {val!r}")


def check_recovery_recipes(
    ages: list[int], items: set[str], tags: set[str], errors: list[str]
) -> None:
    if not RECIPES_JS.is_file():
        errors.append(f"missing recovery script: {RECIPES_JS.relative_to(ROOT).as_posix()}")
        return
    src = RECIPES_JS.read_text(encoding="utf-8")
    matches = re.findall(r"\{\s*age\s*:\s*(\d+)\s*,\s*item\s*:\s*['\"]([^'\"]+)['\"]\s*\}", src)
    found: dict[int, str] = {}
    seen_ing: dict[str, int] = {}
    for age_s, ing in matches:
        age = int(age_s)
        if age in found:
            errors.append(f"oalgocraft_age_books.js: duplicate recipe for Age {age:02d}")
        found[age] = ing
        if ing in seen_ing:
            errors.append(
                f"oalgocraft_age_books.js: ingredient collision {ing!r} shared by Ages "
                f"{seen_ing[ing]:02d} and {age:02d}"
            )
        seen_ing[ing] = age
        if ing.startswith("#"):
            if ing[1:] not in tags:
                errors.append(f"oalgocraft_age_books.js: unknown tag ingredient {ing!r} (Age {age:02d})")
        elif ing not in items:
            errors.append(f"oalgocraft_age_books.js: unknown item ingredient {ing!r} (Age {age:02d})")

    for age in ages:
        if age not in found:
            errors.append(f"oalgocraft_age_books.js: missing recovery recipe for Age {age:02d}")

    for needle in ("'guideme:guide'", "'guideme:guide_id'", "'minecraft:crafting_shapeless'", "'oalgocraft:age_guide'"):
        if needle not in src and needle.replace("'", '"') not in src:
            errors.append(f"oalgocraft_age_books.js: missing expected token {needle}")

    # Cross-check against oalgocraft_gear_recipes.js and recipes.tsv to guarantee zero collisions.
    if GEAR_RECIPES_JS.is_file():
        gear_src = GEAR_RECIPES_JS.read_text(encoding="utf-8")
        if "event.shapeless('oalgocraft:age_guide'" in gear_src and "'oalgocraft:age_guide'" in src:
            # oalgocraft:age_guide is only an output in gear recipes, never a shapeless input there.
            if re.search(r"event\.shapeless\([^)]*\[[^\]]*'oalgocraft:age_guide'", gear_src):
                errors.append("oalgocraft_age_books.js: collides with oalgocraft_gear_recipes.js shapeless input")
    for i, line in enumerate(load_lines("recipes.tsv")):
        if i == 0 or not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        ings = sorted(x.strip() for x in parts[4].split(",") if x.strip())
        if "oalgocraft:age_guide" in ings and len(ings) == 2:
            other = [x for x in ings if x != "oalgocraft:age_guide"]
            if other and other[0] in seen_ing:
                errors.append(
                    f"oalgocraft_age_books.js: Age {seen_ing[other[0]]:02d} collides with existing recipe {parts[0]}"
                )


def check_page_file(
    path: Path,
    rel_page: str,
    all_en_pages: set[str],
    items: set[str],
    blocks: set[str],
    recipes: set[str],
    errors: list[str],
) -> tuple[dict[str, Any] | None, str]:
    rel_repo = path.relative_to(ROOT).as_posix()
    if not REL_PATH_RE.match(rel_page):
        errors.append(f"{rel_repo}: path must use lowercase [a-z0-9_./-] only")
    raw = path.read_text(encoding="utf-8")
    fm, body, fm_err = parse_frontmatter(raw)
    if fm_err:
        errors.append(f"{rel_repo}: {fm_err}")
        return None, raw

    if fm is not None:
        nav = fm.get("navigation")
        if nav is not None:
            title = nav.get("title")
            if not isinstance(title, str) or not title.strip():
                errors.append(f"{rel_repo}: navigation.title is required and must be non-empty")
            max_depth = nav.get("max_depth")
            if max_depth is not None and max_depth < 0:
                errors.append(f"{rel_repo}: navigation.max_depth must be >= 0")
            icon = nav.get("icon")
            if icon:
                if not ID_RE.match(icon):
                    errors.append(f"{rel_repo}: invalid navigation.icon id {icon!r}")
                elif icon not in items:
                    errors.append(f"{rel_repo}: navigation.icon {icon!r} not in pack registry")
            parent = nav.get("parent")
            if parent:
                pref = resolve_page_ref(parent)
                if pref not in all_en_pages:
                    errors.append(f"{rel_repo}: navigation.parent {parent!r} does not exist in guide")
        for iid in fm.get("item_ids", []) or []:
            if not ID_RE.match(iid):
                errors.append(f"{rel_repo}: invalid item_ids entry {iid!r}")
            elif iid not in items:
                errors.append(f"{rel_repo}: item_ids entry {iid!r} not in pack registry")

    cleaned = strip_code(body)

    # Check XML/MDX tags and item/block/recipe IDs.
    for m in TAG_RE.finditer(cleaned):
        closing, tag, attr_str, _self_close = m.groups()
        if tag not in GUIDEME_TAGS:
            # Skip likely comparison expressions like "< 10" (already excluded by [A-Za-z]).
            errors.append(f"{rel_repo}: disallowed/unknown GuideME tag <{closing}{tag}>")
            continue
        if closing:
            continue
        for bm in QUOTED_BOOL_RE.finditer(attr_str):
            battr = bm.group(1)
            bval = (bm.group(2) or bm.group(3)).lower()
            errors.append(
                f"{rel_repo}: <{tag} {battr}=\"{bval}\"> must use JSX boolean expression {{{bval}}}"
            )
        attrs = {am.group(1): (am.group(2) if am.group(2) is not None else am.group(3)) for am in ATTR_RE.finditer(attr_str)}
        if tag in ITEM_ID_TAGS and "id" in attrs:
            iid = attrs["id"]
            if not ID_RE.match(iid):
                errors.append(f"{rel_repo}: <{tag} id={iid!r}> is not a valid Identifier")
            elif iid not in items:
                errors.append(f"{rel_repo}: <{tag} id={iid!r}> not found in pack registry")
        elif tag == "BlockImage" and "id" in attrs:
            bid = attrs["id"]
            if not ID_RE.match(bid):
                errors.append(f"{rel_repo}: <BlockImage id={bid!r}> is not a valid Identifier")
            elif blocks and bid not in blocks:
                errors.append(f"{rel_repo}: <BlockImage id={bid!r}> not found in blocks registry")
        elif tag == "Recipe" and "id" in attrs:
            rid = attrs["id"]
            if not ID_RE.match(rid):
                errors.append(f"{rel_repo}: <Recipe id={rid!r}> is not a valid Identifier")
            elif recipes and rid not in recipes:
                errors.append(f"{rel_repo}: <Recipe id={rid!r}> not found in recipes registry")
        elif tag == "FloatingImage" and "src" in attrs:
            src = attrs["src"].split("#", 1)[0]
            if not re.match(r"^[a-z]+:", src):
                target = (path.parent / src).resolve()
                if not target.is_file():
                    errors.append(f"{rel_repo}: <FloatingImage src={src!r}> missing file")
        elif tag == "a" and "href" in attrs:
            href = attrs["href"].split("#", 1)[0]
            if href and not re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I):
                target = (path.parent / href).resolve()
                if not target.is_file():
                    errors.append(f"{rel_repo}: broken <a href={href!r}>")

    # Check Markdown links & images.
    for m in MD_LINK_RE.finditer(cleaned):
        href = m.group(1).split("#", 1)[0].split("?", 1)[0]
        if not href or re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I):
            continue
        target = (path.parent / href).resolve()
        if not target.is_file():
            errors.append(f"{rel_repo}: broken relative link {m.group(1)!r}")

    return fm, raw


def check_nav_tree(nn: str, parents: dict[str, str | None], errors: list[str]) -> None:
    if "index.md" not in parents:
        errors.append(f"age_{nn}: missing index.md root page")
        return
    # Cycle detection & reachability from index.md.
    for page in sorted(parents):
        if page == "index.md":
            continue
        cur = page
        seen: set[str] = set()
        while cur != "index.md":
            if cur in seen:
                errors.append(f"age_{nn}: navigation.parent cycle involving {page}")
                break
            seen.add(cur)
            p = parents.get(cur)
            if p is None:
                errors.append(f"age_{nn}: orphan page {page} (missing navigation.parent reaching index.md)")
                break
            cur = p


def check_quest_coverage(
    nn: str, age_dir: Path, en_corpus: str, it_corpus: str, errors: list[str]
) -> None:
    qfile = QUEST_DIR / f"age_{nn}.json"
    if not qfile.is_file():
        errors.append(f"age_{nn}: missing quest source {qfile.relative_to(ROOT).as_posix()}")
        return
    qdata = json.loads(qfile.read_text(encoding="utf-8"))
    en_low = en_corpus.lower()
    it_low = it_corpus.lower()
    missing_en: list[str] = []
    missing_it: list[str] = []

    for q in qdata.get("quests", []):
        if q.get("optional", False):
            continue
        key = q["key"]
        title_en = q.get("title", "")
        title_it = q.get("title_it", "")
        task_items = [t.get("item", "") for t in q.get("tasks", []) if t.get("type") == "item" and t.get("item")]
        hit_en = (
            key.lower() in en_low
            or (title_en and title_en.lower() in en_low)
            or any(it.lower() in en_low for it in task_items)
        )
        hit_it = (
            key.lower() in it_low
            or (title_it and title_it.lower() in it_low)
            or any(it.lower() in it_low for it in task_items)
        )
        if not hit_en:
            missing_en.append(f"{key} ({title_en})")
        if not hit_it:
            missing_it.append(f"{key} ({title_it})")

    rel = age_dir.relative_to(ROOT).as_posix()
    if missing_en:
        errors.append(f"{rel}: {len(missing_en)} mandatory quest(s) missing in EN pages: {missing_en[:8]}")
    if missing_it:
        errors.append(f"{rel}: {len(missing_it)} mandatory quest(s) missing in _it_it pages: {missing_it[:8]}")


def check_guide(
    age: int,
    items: set[str],
    blocks: set[str],
    recipes: set[str],
    allow_missing_pages: bool,
    errors: list[str],
) -> None:
    nn = f"{age:02d}"
    age_dir = GUIDES_ROOT / f"age_{nn}"
    if not age_dir.is_dir():
        if not allow_missing_pages:
            errors.append(f"guide directory missing: {age_dir.relative_to(ROOT).as_posix()}")
        return

    en_files: dict[str, Path] = {}
    it_files: dict[str, Path] = {}
    for p in sorted(age_dir.rglob("*.md")):
        rel = p.relative_to(age_dir).as_posix()
        if rel.startswith("_it_it/"):
            it_files[rel[len("_it_it/"):]] = p
        elif rel.startswith("_"):
            errors.append(f"{p.relative_to(ROOT).as_posix()}: unexpected locale prefix folder")
        else:
            en_files[rel] = p

    if "index.md" not in en_files:
        errors.append(f"age_{nn}: missing EN index.md")
    if "index.md" not in it_files:
        errors.append(f"age_{nn}: missing Italian _it_it/index.md")

    for rel in sorted(set(en_files) - set(it_files)):
        errors.append(f"age_{nn}: EN page {rel} missing Italian mirror _it_it/{rel}")
    for rel in sorted(set(it_files) - set(en_files)):
        errors.append(f"age_{nn}: orphan Italian page _it_it/{rel} has no EN counterpart")

    en_page_set = set(en_files)
    en_parents: dict[str, str | None] = {}
    it_parents: dict[str, str | None] = {}
    en_texts: list[str] = []
    it_texts: list[str] = []

    for rel, path in sorted(en_files.items()):
        fm, raw = check_page_file(path, rel, en_page_set, items, blocks, recipes, errors)
        en_texts.append(raw)
        if fm and fm.get("navigation"):
            p = fm["navigation"].get("parent")
            en_parents[rel] = resolve_page_ref(p) if p else None
        else:
            en_parents[rel] = None

    for rel, path in sorted(it_files.items()):
        fm, raw = check_page_file(path, rel, en_page_set, items, blocks, recipes, errors)
        it_texts.append(raw)
        if fm and fm.get("navigation"):
            p = fm["navigation"].get("parent")
            it_parents[rel] = resolve_page_ref(p) if p else None
        else:
            it_parents[rel] = None

    check_nav_tree(nn, en_parents, errors)
    check_nav_tree(nn, it_parents, errors)
    check_quest_coverage(nn, age_dir, "\n".join(en_texts), "\n".join(it_texts), errors)


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate OalgoCraft GuideME Age books.")
    ap.add_argument("--allow-missing-pages", action="store_true",
                    help="Validate descriptors, assets, lang keys, and recovery recipes even before pages are written.")
    ap.add_argument("--ages", default="1-16", help="Age range/list, e.g. '1-4' or '1,3,5'.")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    ages: list[int] = []
    for part in args.ages.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            ages.extend(range(int(lo), int(hi) + 1))
        elif part:
            ages.append(int(part))
    ages = sorted(set(ages))
    if not ages or any(not 1 <= a <= 16 for a in ages):
        print(f"Invalid --ages value: {args.ages}", file=sys.stderr)
        return 2

    errors: list[str] = []
    items, blocks, recipes, tags = load_registry()
    if not items:
        errors.append("pack registry not found (expected ci/registry/items.txt.xz or _build/registry/items.txt)")

    en_lang = json.loads(LANG_EN.read_text(encoding="utf-8")) if LANG_EN.is_file() else {}
    it_lang = json.loads(LANG_IT.read_text(encoding="utf-8")) if LANG_IT.is_file() else {}

    for age in ages:
        check_descriptor(f"{age:02d}", en_lang, it_lang, errors)
    check_recovery_recipes(ages, items, tags, errors)
    for age in ages:
        check_guide(age, items, blocks, recipes, args.allow_missing_pages, errors)

    if not args.quiet:
        for e in errors:
            print(f"FAIL: {e}")
    print(f"check_age_books: {len(ages)} age(s), {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
