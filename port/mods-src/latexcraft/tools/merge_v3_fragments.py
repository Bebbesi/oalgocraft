#!/usr/bin/env python3
"""Deterministic LatexCraft V3 fragment merger.

Reads ``tools/v3_fragments/*.json`` (sorted alphabetically; files starting with
``_`` or ``.`` are ignored) and deterministically merges:

  1. ``lang_en``            -> ``src/main/resources/assets/latexcraft/lang/en_us.json``
  2. ``lang_it``            -> ``src/main/resources/assets/latexcraft/lang/it_it.json``
  3. ``tags``               -> ``src/main/resources/data/<ns>/tags/<type>/<path>.json``
  4. ``creative_tab_items`` -> ``src/main/java/com/latexcraft/v3/ModV3CreativeEntries.java``
  5. ``bootstrap_modules``  -> ``src/main/java/com/latexcraft/v3/ModV3Bootstrap.java``
  6. ``client_modules``     -> ``src/main/java/com/latexcraft/v3/client/ModV3ClientBootstrap.java``
  7. ``biome_entries``      -> ``src/main/resources/data/latexcraft/dimension/latex_dimension.json``
  8. ``sounds_extra``       -> ``src/main/resources/assets/latexcraft/sounds.json``

Idempotency & Ownership Safety:
  - Tracks fragment-managed keys in ``tools/.v3_merge_manifest.json`` so re-runs
    cleanly update or remove keys edited in fragments without ever clobbering
    existing v1/v2 base entries, ``lc1-sound-fix`` tuned sound entries, or
    ``lc1-wg-noise-cav`` optimized 62-biome multi-noise coordinates.
  - Writes UTF-8 without BOM and LF line endings everywhere (zero BOM defects).
  - Preserves file timestamps when generated/merged output is byte-identical.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MOD_ID = "latexcraft"

CATEGORY_ORDER: tuple[str, ...] = (
    "machines",
    "fluids",
    "ores",
    "minerals",
    "trees",
    "flora",
    "geology",
    "structure",
    "decor",
    "weapons",
    "armor",
    "tools",
    "consumables",
    "relics",
    "spawn_eggs",
    "misc",
)

FORBIDDEN_PLURAL_TAG_PREFIXES: dict[str, str] = {
    "blocks/": "block/",
    "items/": "item/",
    "fluids/": "fluid/",
    "entity_types/": "entity_type/",
    "damage_types/": "damage_type/",
    "worldgen/biomes/": "worldgen/biome/",
    "worldgen/structures/": "worldgen/structure/",
}

# Standard vanilla building/wood block tags that must stay 1:1 mirrored in minecraft:item/<name>
MIRRORED_VANILLA_BLOCK_TO_ITEM_TAGS: frozenset[str] = frozenset({
    "doors",
    "fence_gates",
    "fences",
    "leaves",
    "logs",
    "logs_that_burn",
    "planks",
    "saplings",
    "slabs",
    "stairs",
    "trapdoors",
    "walls",
    "wooden_doors",
    "wooden_fences",
    "wooden_slabs",
    "wooden_stairs",
    "wooden_trapdoors",
})

REQUIRED_BIOME_PARAM_KEYS: tuple[str, ...] = (
    "continentalness",
    "depth",
    "erosion",
    "humidity",
    "offset",
    "temperature",
    "weirdness",
)

JAVA_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
JAVA_CLASS_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)+$")
LOWER_PATH_RE = re.compile(r"^[a-z0-9_]+$")
RESOURCE_LOC_RE = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")
FORMAT_SPEC_RE = re.compile(r"%(?:(\d+)\$)?([-#+ 0,(]*)?(\d+)?(?:\.(\d+))?([a-zA-Z%])")


@dataclass(frozen=True)
class ModuleSpec:
    class_name: str
    method: str | None
    zero_arg: bool
    game_events_method: str | None
    game_events_zero_arg: bool
    order: int
    optional: bool
    source_file: str
    attributes_method: str | None = None
    spawn_placements_method: str | None = None


@dataclass
class MergeContext:
    mod_root: Path
    fragments_dir: Path
    manifest_path: Path
    dry_run: bool = False
    check_only: bool = False
    strict: bool = False
    skip_biomes: bool = False
    force_biome_params: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    written_files: list[str] = field(default_factory=list)
    unchanged_files: list[str] = field(default_factory=list)

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def read_json_no_bom(path: Path, ctx: MergeContext) -> Any:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        ctx.error(f"UTF-8 BOM detected in {path.as_posix()} (must be UTF-8 without BOM)")
        text = raw[3:].decode("utf-8")
    else:
        text = raw.decode("utf-8")
    return json.loads(text)


def write_text_if_changed(path: Path, content: str, ctx: MergeContext) -> bool:
    normalized = content.replace("\r\n", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    encoded = normalized.encode("utf-8")
    rel = path.relative_to(ctx.mod_root).as_posix()
    if path.is_file() and path.read_bytes() == encoded:
        ctx.unchanged_files.append(rel)
        return False
    ctx.written_files.append(rel)
    if not ctx.dry_run and not ctx.check_only:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded)
    return True


def write_json_if_changed(path: Path, data: Any, ctx: MergeContext, *, sort_keys: bool = False) -> bool:
    rendered = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=sort_keys) + "\n"
    return write_text_if_changed(path, rendered, ctx)


def extract_format_placeholders(value: str) -> list[str]:
    placeholders: list[str] = []
    for match in FORMAT_SPEC_RE.finditer(value):
        conv = match.group(5)
        if conv == "%":
            continue
        pos = match.group(1) or ""
        placeholders.append(f"{pos}${conv}" if pos else conv)
    return placeholders


def parse_method_token(raw_method: str | None, default_zero_arg: bool = False) -> tuple[str | None, bool]:
    if raw_method is None:
        return None, default_zero_arg
    token = raw_method.strip()
    if not token:
        return None, default_zero_arg
    zero_arg = default_zero_arg
    if token.endswith("()"):
        token = token[:-2].strip()
        zero_arg = True
    return token, zero_arg


def parse_module_entry(
    entry: Any,
    *,
    default_method: str,
    is_client: bool,
    source_file: str,
    ctx: MergeContext,
) -> ModuleSpec | None:
    if isinstance(entry, str):
        raw = entry.strip()
        if not raw:
            ctx.error(f"{source_file}: empty module entry")
            return None
        if "#" in raw:
            cls_part, method_part = raw.split("#", 1)
            cls_name = cls_part.strip()
            method_name, zero_arg = parse_method_token(method_part)
        else:
            cls_name = raw
            method_name = default_method
            zero_arg = False
        game_method = None
        game_zero_arg = False
        attributes_method = None
        spawn_placements_method = None
        order = 100
        optional = False
    elif isinstance(entry, dict):
        cls_name = str(entry.get("class", "")).strip()
        if "method" in entry:
            raw_m = entry["method"]
            method_name, zero_arg = parse_method_token(
                None if raw_m is None else str(raw_m),
                bool(entry.get("zero_arg", False)),
            )
        else:
            method_name = default_method
            zero_arg = bool(entry.get("zero_arg", False))
        raw_ge = entry.get("game_events_method")
        game_method, game_zero_arg = parse_method_token(
            None if raw_ge is None else str(raw_ge),
            bool(entry.get("game_events_zero_arg", False)),
        )
        raw_attr = entry.get("attributes_method")
        attributes_method, _ = parse_method_token(None if raw_attr is None else str(raw_attr))
        raw_spawn = entry.get("spawn_placements_method")
        spawn_placements_method, _ = parse_method_token(None if raw_spawn is None else str(raw_spawn))
        try:
            order = int(entry.get("order", 100))
        except (TypeError, ValueError):
            ctx.error(f"{source_file}: non-integer 'order' for module '{cls_name}'")
            return None
        optional = bool(entry.get("optional", False))
    else:
        ctx.error(f"{source_file}: invalid module entry type {type(entry).__name__}")
        return None

    if not JAVA_CLASS_RE.match(cls_name):
        ctx.error(f"{source_file}: invalid Java class name '{cls_name}'")
        return None
    if method_name is not None and not JAVA_IDENT_RE.match(method_name):
        ctx.error(f"{source_file}: invalid Java method name '{method_name}' on '{cls_name}'")
        return None
    if game_method is not None and not JAVA_IDENT_RE.match(game_method):
        ctx.error(f"{source_file}: invalid game_events_method '{game_method}' on '{cls_name}'")
        return None
    if attributes_method is not None and not JAVA_IDENT_RE.match(attributes_method):
        ctx.error(f"{source_file}: invalid attributes_method '{attributes_method}' on '{cls_name}'")
        return None
    if spawn_placements_method is not None and not JAVA_IDENT_RE.match(spawn_placements_method):
        ctx.error(f"{source_file}: invalid spawn_placements_method '{spawn_placements_method}' on '{cls_name}'")
        return None
    if (
        method_name is None
        and game_method is None
        and attributes_method is None
        and spawn_placements_method is None
    ):
        ctx.error(
            f"{source_file}: module '{cls_name}' has none of 'method', 'game_events_method', "
            f"'attributes_method', or 'spawn_placements_method'"
        )
        return None

    pkg_segments = cls_name.split(".")[:-1]
    has_client_segment = "client" in pkg_segments
    if not is_client:
        if has_client_segment or cls_name.startswith("net.minecraft.client."):
            ctx.error(
                f"{source_file}: common bootstrap_modules entry '{cls_name}' references a client package "
                f"(DedicatedServerSideSafetyTest forbids client refs in common classes; move to client_modules)"
            )
            return None
        if optional and (attributes_method is not None or spawn_placements_method is not None):
            ctx.error(
                f"{source_file}: optional module '{cls_name}' cannot use attributes_method/spawn_placements_method"
            )
            return None
    else:
        if game_method is not None:
            ctx.warn(
                f"{source_file}: client_modules entry '{cls_name}' sets 'game_events_method'; "
                f"prefer registering client NeoForge.EVENT_BUS listeners inside initClient"
            )
        if attributes_method is not None or spawn_placements_method is not None:
            ctx.error(
                f"{source_file}: client_modules entry '{cls_name}' cannot declare common entity attribute/spawn listeners"
            )
            return None
        if not has_client_segment:
            ctx.error(
                f"{source_file}: client_modules entry '{cls_name}' MUST live inside a '.client.' subpackage "
                f"(required by DedicatedServerSideSafetyTest)"
            )
            return None

    return ModuleSpec(
        class_name=cls_name,
        method=method_name,
        zero_arg=zero_arg,
        game_events_method=game_method,
        game_events_zero_arg=game_zero_arg,
        order=order,
        optional=optional,
        source_file=source_file,
        attributes_method=attributes_method,
        spawn_placements_method=spawn_placements_method,
    )


def normalize_item_path(raw: str, source_file: str, ctx: MergeContext) -> str | None:
    token = raw.strip()
    if token.startswith(f"{MOD_ID}:"):
        token = token[len(MOD_ID) + 1 :]
    if not LOWER_PATH_RE.match(token):
        ctx.error(
            f"{source_file}: invalid creative_tab_items ID '{raw}' "
            f"(expected lowercase [a-z0-9_]+ or '{MOD_ID}:<path>')"
        )
        return None
    return token


def parse_tag_key(raw_key: str, source_file: str, ctx: MergeContext) -> tuple[str, str] | None:
    key = raw_key.strip()
    if key.startswith("#"):
        key = key[1:]
    # Support "data/<ns>/tags/<type>/<path>.json" shorthand cleanly as well
    m_data = re.match(r"^data/([a-z0-9_.-]+)/tags/([a-z0-9_./-]+?)(?:\.json)?$", key)
    if m_data:
        ns, rel = m_data.group(1), m_data.group(2)
    elif ":" in key:
        ns, rel = key.split(":", 1)
        if rel.endswith(".json"):
            rel = rel[:-5]
    else:
        ctx.error(
            f"{source_file}: invalid tag key '{raw_key}' "
            f"(expected '<namespace>:<singular_type>/<path>', e.g. 'minecraft:block/mineable/pickaxe')"
        )
        return None

    if not re.match(r"^[a-z0-9_.-]+$", ns) or not re.match(r"^[a-z0-9_/-]+$", rel) or "/" not in rel:
        ctx.error(
            f"{source_file}: malformed tag target '{raw_key}' "
            f"(must contain registry type and path, e.g. 'minecraft:block/mineable/pickaxe')"
        )
        return None

    for bad_prefix, good_prefix in FORBIDDEN_PLURAL_TAG_PREFIXES.items():
        if rel.startswith(bad_prefix):
            ctx.error(
                f"{source_file}: legacy plural tag folder in '{raw_key}' — "
                f"MC 26.4 requires singular '{ns}:{good_prefix}{rel[len(bad_prefix):]}'"
            )
            return None

    return ns, rel


def tag_value_identity(val: Any) -> str:
    if isinstance(val, str):
        return f"str:{val}"
    if isinstance(val, dict):
        return f"obj:{val.get('id', '')}:{bool(val.get('required', True))}"
    return f"other:{json.dumps(val, sort_keys=True)}"


def validate_biome_entry(raw: Any, source_file: str, ctx: MergeContext) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        ctx.error(f"{source_file}: biome_entries element must be an object")
        return None
    biome_id = str(raw.get("biome", "")).strip()
    if not RESOURCE_LOC_RE.match(biome_id):
        ctx.error(f"{source_file}: invalid biome ID '{biome_id}' (expected '<ns>:<path>')")
        return None
    params = raw.get("parameters")
    if not isinstance(params, dict):
        ctx.error(f"{source_file}: biome '{biome_id}' missing 'parameters' object")
        return None

    clean_params: dict[str, Any] = {}
    for axis in REQUIRED_BIOME_PARAM_KEYS:
        if axis not in params:
            ctx.error(f"{source_file}: biome '{biome_id}' missing parameter '{axis}'")
            return None
        v = params[axis]
        if axis == "offset":
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                ctx.error(f"{source_file}: biome '{biome_id}' parameter 'offset' must be numeric")
                return None
            clean_params[axis] = float(v)
        else:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                clean_params[axis] = float(v)
            elif (
                isinstance(v, list)
                and len(v) == 2
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
            ):
                lo, hi = float(v[0]), float(v[1])
                if lo > hi:
                    ctx.error(f"{source_file}: biome '{biome_id}' parameter '{axis}' has min > max ({lo} > {hi})")
                    return None
                clean_params[axis] = [lo, hi]
            else:
                ctx.error(
                    f"{source_file}: biome '{biome_id}' parameter '{axis}' must be float or [min, max]"
                )
                return None

    return {"biome": biome_id, "parameters": clean_params}


def generate_mod_v3_bootstrap_java(modules: list[ModuleSpec]) -> str:
    sorted_mods = sorted(
        modules,
        key=lambda m: (
            m.order,
            m.class_name,
            m.method or "",
            m.game_events_method or "",
            m.attributes_method or "",
            m.spawn_placements_method or "",
        ),
    )
    has_optional = any(m.optional for m in sorted_mods)
    has_mod_bus_calls = any(
        m.method is not None or m.attributes_method is not None or m.spawn_placements_method is not None
        for m in sorted_mods
    )
    has_game_bus_calls = any(m.game_events_method is not None for m in sorted_mods)

    lines: list[str] = [
        "package com.latexcraft.v3;",
        "",
        "// AUTO-GENERATED by tools/merge_v3_fragments.py — DO NOT EDIT MANUALLY.",
        "// Register V3 common modules via tools/v3_fragments/<worker>.json -> \"bootstrap_modules\".",
        "",
        "import com.latexcraft.LatexCraft;",
    ]
    if has_optional:
        lines.append("import java.lang.reflect.InvocationTargetException;")
        lines.append("import java.lang.reflect.Method;")
    lines.extend([
        "import java.util.List;",
        "import java.util.concurrent.atomic.AtomicBoolean;",
        "import net.neoforged.bus.api.IEventBus;",
        "",
        "/**",
        " * Central deterministic bootstrap registry for LatexCraft V3 common/server modules.",
        " *",
        " * <p>Invoked from {@link LatexCraft} during mod construction. Safe and side-clean on both",
        " * dedicated servers and clients; compiles cleanly with zero fragments.",
        " */",
        "public final class ModV3Bootstrap {",
        "    private static final AtomicBoolean MOD_BUS_REGISTERED = new AtomicBoolean(false);",
        "    private static final AtomicBoolean GAME_BUS_REGISTERED = new AtomicBoolean(false);",
        "",
    ])

    if not sorted_mods:
        lines.append("    public static final List<String> REGISTERED_MODULES = List.of();")
    else:
        lines.append("    public static final List<String> REGISTERED_MODULES = List.of(")
        for idx, mod in enumerate(sorted_mods):
            comma = "," if idx + 1 < len(sorted_mods) else ""
            descriptor = mod.class_name
            if mod.method:
                descriptor += f"#{mod.method}" + ("()" if mod.zero_arg else "(IEventBus)")
            if mod.attributes_method:
                descriptor += f"+attr:{mod.attributes_method}"
            if mod.spawn_placements_method:
                descriptor += f"+spawn:{mod.spawn_placements_method}"
            if mod.game_events_method:
                descriptor += f"+game:{mod.game_events_method}" + ("()" if mod.game_events_zero_arg else "(IEventBus)")
            lines.append(f'            "{descriptor}"{comma}')
        lines.append("    );")

    lines.extend([
        "",
        "    private ModV3Bootstrap() {}",
        "",
        "    /**",
        "     * Idempotently attaches all V3 common module {@code DeferredRegister}s and mod-bus listeners.",
        "     */",
        "    public static void registerAll(IEventBus modEventBus) {",
        "        if (modEventBus == null || !MOD_BUS_REGISTERED.compareAndSet(false, true)) {",
        "            return;",
        "        }",
    ])

    if not has_mod_bus_calls:
        lines.append("        // No V3 common mod-bus modules merged yet.")
    else:
        for mod in sorted_mods:
            if mod.method is not None:
                if mod.optional:
                    if mod.zero_arg:
                        lines.append(f'        invokeOptionalZeroArg("{mod.class_name}", "{mod.method}");')
                    else:
                        lines.append(f'        invokeOptionalBus("{mod.class_name}", "{mod.method}", modEventBus);')
                else:
                    if mod.zero_arg:
                        lines.append(f"        {mod.class_name}.{mod.method}();")
                    else:
                        lines.append(f"        {mod.class_name}.{mod.method}(modEventBus);")
            if mod.attributes_method is not None:
                lines.append(f"        modEventBus.addListener({mod.class_name}::{mod.attributes_method});")
            if mod.spawn_placements_method is not None:
                lines.append(f"        modEventBus.addListener({mod.class_name}::{mod.spawn_placements_method});")

    lines.extend([
        '        LatexCraft.LOGGER.info("LatexCraft V3 common bootstrap initialized ({} modules)", REGISTERED_MODULES.size());',
        "    }",
        "",
        "    /**",
        "     * Idempotently registers all V3 common NeoForge game-bus event listeners.",
        "     */",
        "    public static void registerGameEvents(IEventBus gameEventBus) {",
        "        if (gameEventBus == null || !GAME_BUS_REGISTERED.compareAndSet(false, true)) {",
        "            return;",
        "        }",
    ])

    if not has_game_bus_calls:
        lines.append("        // No V3 common game-bus listeners merged yet.")
    else:
        for mod in sorted_mods:
            if mod.game_events_method is None:
                continue
            if mod.optional:
                if mod.game_events_zero_arg:
                    lines.append(f'        invokeOptionalZeroArg("{mod.class_name}", "{mod.game_events_method}");')
                else:
                    lines.append(f'        invokeOptionalBus("{mod.class_name}", "{mod.game_events_method}", gameEventBus);')
            else:
                if mod.game_events_zero_arg:
                    lines.append(f"        {mod.class_name}.{mod.game_events_method}();")
                else:
                    lines.append(f"        {mod.class_name}.{mod.game_events_method}(gameEventBus);")

    lines.extend([
        "    }",
        "",
        "    public static boolean isModBusRegistered() {",
        "        return MOD_BUS_REGISTERED.get();",
        "    }",
        "",
        "    public static boolean isGameBusRegistered() {",
        "        return GAME_BUS_REGISTERED.get();",
        "    }",
    ])

    if has_optional:
        lines.extend([
            "",
            "    private static void invokeOptionalBus(String className, String methodName, IEventBus bus) {",
            "        try {",
            "            Class<?> cls = Class.forName(className);",
            "            Method m = cls.getMethod(methodName, IEventBus.class);",
            "            m.invoke(null, bus);",
            "        } catch (ClassNotFoundException e) {",
            '            LatexCraft.LOGGER.info("Skipping optional V3 common module {} (not present)", className);',
            "        } catch (InvocationTargetException e) {",
            '            throw new IllegalStateException("Failed invoking V3 module " + className + "#" + methodName, e.getCause());',
            "        } catch (ReflectiveOperationException e) {",
            '            throw new IllegalStateException("Invalid V3 module contract " + className + "#" + methodName, e);',
            "        }",
            "    }",
            "",
            "    private static void invokeOptionalZeroArg(String className, String methodName) {",
            "        try {",
            "            Class<?> cls = Class.forName(className);",
            "            Method m = cls.getMethod(methodName);",
            "            m.invoke(null);",
            "        } catch (ClassNotFoundException e) {",
            '            LatexCraft.LOGGER.info("Skipping optional V3 common module {} (not present)", className);',
            "        } catch (InvocationTargetException e) {",
            '            throw new IllegalStateException("Failed invoking V3 module " + className + "#" + methodName, e.getCause());',
            "        } catch (ReflectiveOperationException e) {",
            '            throw new IllegalStateException("Invalid V3 module contract " + className + "#" + methodName, e);',
            "        }",
            "    }",
        ])

    lines.append("}")
    return "\n".join(lines) + "\n"


def generate_mod_v3_client_bootstrap_java(modules: list[ModuleSpec]) -> str:
    sorted_mods = sorted(modules, key=lambda m: (m.order, m.class_name, m.method or ""))
    has_optional = any(m.optional for m in sorted_mods)

    lines: list[str] = [
        "package com.latexcraft.v3.client;",
        "",
        "// AUTO-GENERATED by tools/merge_v3_fragments.py — DO NOT EDIT MANUALLY.",
        "// Register V3 client-only modules via tools/v3_fragments/<worker>.json -> \"client_modules\".",
        "",
        "import com.latexcraft.LatexCraft;",
    ]
    if has_optional:
        lines.append("import java.lang.reflect.InvocationTargetException;")
        lines.append("import java.lang.reflect.Method;")
    lines.extend([
        "import java.util.List;",
        "import java.util.concurrent.atomic.AtomicBoolean;",
        "import net.neoforged.bus.api.IEventBus;",
        "",
        "/**",
        " * Central deterministic client-only bootstrap registry for LatexCraft V3 visual/UI/renderer modules.",
        " *",
        " * <p>Lives strictly inside {@code com.latexcraft.v3.client} and is invoked from {@link LatexCraft}",
        " * behind {@code FMLEnvironment.getDist().isClient()} so dedicated servers never load client classes.",
        " */",
        "public final class ModV3ClientBootstrap {",
        "    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);",
        "",
    ])

    if not sorted_mods:
        lines.append("    public static final List<String> REGISTERED_CLIENT_MODULES = List.of();")
    else:
        lines.append("    public static final List<String> REGISTERED_CLIENT_MODULES = List.of(")
        for idx, mod in enumerate(sorted_mods):
            comma = "," if idx + 1 < len(sorted_mods) else ""
            sig = "()" if mod.zero_arg else "(IEventBus)"
            lines.append(f'            "{mod.class_name}#{mod.method}{sig}"{comma}')
        lines.append("    );")

    lines.extend([
        "",
        "    private ModV3ClientBootstrap() {}",
        "",
        "    /**",
        "     * Idempotently initializes all V3 client modules on {@code Dist.CLIENT}.",
        "     */",
        "    public static void initClient(IEventBus modEventBus) {",
        "        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {",
        "            return;",
        "        }",
    ])

    if not sorted_mods:
        lines.append("        // No V3 client modules merged yet.")
    else:
        for mod in sorted_mods:
            if mod.method is None:
                continue
            if mod.optional:
                if mod.zero_arg:
                    lines.append(f'        invokeOptionalZeroArg("{mod.class_name}", "{mod.method}");')
                else:
                    lines.append(f'        invokeOptionalBus("{mod.class_name}", "{mod.method}", modEventBus);')
            else:
                if mod.zero_arg:
                    lines.append(f"        {mod.class_name}.{mod.method}();")
                else:
                    lines.append(f"        {mod.class_name}.{mod.method}(modEventBus);")

    lines.extend([
        '        LatexCraft.LOGGER.info("LatexCraft V3 client bootstrap initialized ({} modules)", REGISTERED_CLIENT_MODULES.size());',
        "    }",
        "",
        "    public static boolean isInitialized() {",
        "        return INITIALIZED.get();",
        "    }",
    ])

    if has_optional:
        lines.extend([
            "",
            "    private static void invokeOptionalBus(String className, String methodName, IEventBus bus) {",
            "        try {",
            "            Class<?> cls = Class.forName(className);",
            "            Method m = cls.getMethod(methodName, IEventBus.class);",
            "            m.invoke(null, bus);",
            "        } catch (ClassNotFoundException e) {",
            '            LatexCraft.LOGGER.info("Skipping optional V3 client module {} (not present)", className);',
            "        } catch (InvocationTargetException e) {",
            '            throw new IllegalStateException("Failed invoking V3 client module " + className + "#" + methodName, e.getCause());',
            "        } catch (ReflectiveOperationException e) {",
            '            throw new IllegalStateException("Invalid V3 client module contract " + className + "#" + methodName, e);',
            "        }",
            "    }",
            "",
            "    private static void invokeOptionalZeroArg(String className, String methodName) {",
            "        try {",
            "            Class<?> cls = Class.forName(className);",
            "            Method m = cls.getMethod(methodName);",
            "            m.invoke(null);",
            "        } catch (ClassNotFoundException e) {",
            '            LatexCraft.LOGGER.info("Skipping optional V3 client module {} (not present)", className);',
            "        } catch (InvocationTargetException e) {",
            '            throw new IllegalStateException("Failed invoking V3 client module " + className + "#" + methodName, e.getCause());',
            "        } catch (ReflectiveOperationException e) {",
            '            throw new IllegalStateException("Invalid V3 client module contract " + className + "#" + methodName, e);',
            "        }",
            "    }",
        ])

    lines.append("}")
    return "\n".join(lines) + "\n"


def generate_mod_v3_creative_entries_java(items_by_category: dict[str, list[str]]) -> str:
    ordered_categories = list(CATEGORY_ORDER) + sorted(
        c for c in items_by_category.keys() if c not in CATEGORY_ORDER
    )

    flattened: list[tuple[str, str]] = []
    seen: set[str] = set()
    for cat in ordered_categories:
        for item_id in items_by_category.get(cat, []):
            if item_id not in seen:
                seen.add(item_id)
                flattened.append((cat, item_id))

    lines: list[str] = [
        "package com.latexcraft.v3;",
        "",
        "// AUTO-GENERATED by tools/merge_v3_fragments.py — DO NOT EDIT MANUALLY.",
        "// Register V3 creative tab entries via tools/v3_fragments/<worker>.json -> \"creative_tab_items\".",
        "",
        "import java.util.ArrayList;",
        "import java.util.Collection;",
        "import java.util.HashSet;",
        "import java.util.LinkedHashSet;",
        "import java.util.List;",
        "import java.util.Set;",
        "",
        "/**",
        " * Deterministic creative-tab display order for all LatexCraft V3 items and block items.",
        " *",
        " * <p>Consumed by {@link com.latexcraft.ModCreativeTab} immediately after v1 and v2 items with",
        " * automatic deduplication.",
        " */",
        "public final class ModV3CreativeEntries {",
    ]

    if not flattened:
        lines.append("    public static final List<String> CURATED_V3_ITEM_IDS = List.of();")
    else:
        lines.append("    public static final List<String> CURATED_V3_ITEM_IDS = List.of(")
        current_cat: str | None = None
        for idx, (cat, item_id) in enumerate(flattened):
            if cat != current_cat:
                lines.append(f"            // Category: {cat}")
                current_cat = cat
            comma = "," if idx + 1 < len(flattened) else ""
            lines.append(f'            "{item_id}"{comma}')
        lines.append("    );")

    lines.extend([
        "",
        "    private ModV3CreativeEntries() {}",
        "",
        "    /** Returns the full canonical V3 item display list. */",
        "    public static List<String> resolveOrderedV3ItemPaths() {",
        "        return CURATED_V3_ITEM_IDS;",
        "    }",
        "",
        "    /**",
        "     * Emits all registered paths present in {@link #CURATED_V3_ITEM_IDS} first (in curated",
        "     * category order), followed by any additional registered V3 paths with zero duplicates.",
        "     */",
        "    public static List<String> resolveOrderedV3ItemPaths(Collection<String> availablePaths) {",
        "        if (availablePaths == null || availablePaths.isEmpty()) {",
        "            return List.of();",
        "        }",
        "        Set<String> available = new LinkedHashSet<>(availablePaths);",
        "        List<String> ordered = new ArrayList<>(available.size());",
        "        Set<String> emitted = new HashSet<>(available.size());",
        "        for (String curated : CURATED_V3_ITEM_IDS) {",
        "            if (available.contains(curated) && emitted.add(curated)) {",
        "                ordered.add(curated);",
        "            }",
        "        }",
        "        for (String extra : available) {",
        "            if (extra != null && emitted.add(extra)) {",
        "                ordered.add(extra);",
        "            }",
        "        }",
        "        return List.copyOf(ordered);",
        "    }",
        "}",
    ])
    return "\n".join(lines) + "\n"


def load_previous_manifest(manifest_path: Path, ctx: MergeContext) -> dict[str, Any]:
    if not manifest_path.is_file():
        return {
            "lang_en_keys": [],
            "lang_it_keys": [],
            "sounds_extra_keys": [],
            "biome_ids": [],
            "tags": {},
        }
    try:
        data = read_json_no_bom(manifest_path, ctx)
        if isinstance(data, dict):
            return data
    except Exception as exc:  # pragma: no cover - defensive
        ctx.warn(f"Ignoring unreadable previous manifest {manifest_path.as_posix()}: {exc}")
    return {
        "lang_en_keys": [],
        "lang_it_keys": [],
        "sounds_extra_keys": [],
        "biome_ids": [],
        "tags": {},
    }


def run_merge(ctx: MergeContext) -> dict[str, Any]:
    res_root = ctx.mod_root / "src" / "main" / "resources"
    assets_root = res_root / "assets" / MOD_ID
    data_root = res_root / "data"
    java_v3_root = ctx.mod_root / "src" / "main" / "java" / "com" / MOD_ID / "v3"

    prev_manifest = load_previous_manifest(ctx.manifest_path, ctx)

    fragment_paths: list[Path] = []
    if ctx.fragments_dir.is_dir():
        fragment_paths = sorted(
            p
            for p in ctx.fragments_dir.glob("*.json")
            if p.is_file() and not p.name.startswith(("_", "."))
        )

    bootstrap_modules: list[ModuleSpec] = []
    client_modules: list[ModuleSpec] = []
    seen_bootstrap_keys: dict[tuple[str, str | None, str | None, str | None, str | None], str] = {}
    seen_client_keys: dict[tuple[str, str | None], str] = {}

    creative_items: dict[str, list[str]] = {}
    creative_item_owner: dict[str, str] = {}

    frag_lang_en: dict[str, str] = {}
    frag_lang_en_owner: dict[str, str] = {}
    frag_lang_it: dict[str, str] = {}
    frag_lang_it_owner: dict[str, str] = {}

    frag_tags: dict[tuple[str, str], list[Any]] = {}
    frag_tag_seen: dict[tuple[str, str], set[str]] = {}

    frag_biomes: dict[str, dict[str, Any]] = {}
    frag_biome_owner: dict[str, str] = {}

    frag_sounds: dict[str, dict[str, Any]] = {}
    frag_sound_owner: dict[str, str] = {}

    for frag_path in fragment_paths:
        src_name = frag_path.name
        try:
            doc = read_json_no_bom(frag_path, ctx)
        except Exception as exc:
            ctx.error(f"{src_name}: invalid JSON ({exc})")
            continue
        if not isinstance(doc, dict):
            ctx.error(f"{src_name}: root JSON must be an object")
            continue

        # 1. bootstrap_modules
        raw_boot = doc.get("bootstrap_modules", [])
        if raw_boot is not None:
            if not isinstance(raw_boot, list):
                ctx.error(f"{src_name}: 'bootstrap_modules' must be a list")
            else:
                for entry in raw_boot:
                    spec = parse_module_entry(
                        entry,
                        default_method="register",
                        is_client=False,
                        source_file=src_name,
                        ctx=ctx,
                    )
                    if spec is None:
                        continue
                    dedup_key = (
                        spec.class_name,
                        spec.method,
                        spec.game_events_method,
                        spec.attributes_method,
                        spec.spawn_placements_method,
                    )
                    if dedup_key in seen_bootstrap_keys:
                        ctx.warn(
                            f"{src_name}: duplicate bootstrap module {spec.class_name} "
                            f"(already declared in {seen_bootstrap_keys[dedup_key]})"
                        )
                        continue
                    seen_bootstrap_keys[dedup_key] = src_name
                    bootstrap_modules.append(spec)

        # 2. client_modules
        raw_client = doc.get("client_modules", [])
        if raw_client is not None:
            if not isinstance(raw_client, list):
                ctx.error(f"{src_name}: 'client_modules' must be a list")
            else:
                for entry in raw_client:
                    spec = parse_module_entry(
                        entry,
                        default_method="initClient",
                        is_client=True,
                        source_file=src_name,
                        ctx=ctx,
                    )
                    if spec is None:
                        continue
                    dedup_key = (spec.class_name, spec.method)
                    if dedup_key in seen_client_keys:
                        ctx.warn(
                            f"{src_name}: duplicate client module {spec.class_name} "
                            f"(already declared in {seen_client_keys[dedup_key]})"
                        )
                        continue
                    seen_client_keys[dedup_key] = src_name
                    client_modules.append(spec)

        # 3. creative_tab_items
        raw_creative = doc.get("creative_tab_items")
        if raw_creative is not None:
            pairs: list[tuple[str, str]] = []
            if isinstance(raw_creative, list):
                for item in raw_creative:
                    if isinstance(item, str):
                        norm = normalize_item_path(item, src_name, ctx)
                        if norm:
                            pairs.append(("misc", norm))
                    elif isinstance(item, dict):
                        cat = str(item.get("category", "misc")).strip().lower() or "misc"
                        norm = normalize_item_path(str(item.get("id", "")), src_name, ctx)
                        if norm:
                            pairs.append((cat, norm))
                    else:
                        ctx.error(f"{src_name}: invalid entry in 'creative_tab_items': {item!r}")
            elif isinstance(raw_creative, dict):
                for cat_raw, items_list in raw_creative.items():
                    cat = str(cat_raw).strip().lower() or "misc"
                    if not isinstance(items_list, list):
                        ctx.error(f"{src_name}: creative_tab_items['{cat}'] must be a list")
                        continue
                    for item in items_list:
                        if not isinstance(item, str):
                            ctx.error(f"{src_name}: creative_tab_items['{cat}'] entry must be a string")
                            continue
                        norm = normalize_item_path(item, src_name, ctx)
                        if norm:
                            pairs.append((cat, norm))
            else:
                ctx.error(f"{src_name}: 'creative_tab_items' must be a list or category->list object")

            for cat, norm_id in pairs:
                if norm_id in creative_item_owner:
                    ctx.warn(
                        f"{src_name}: duplicate creative_tab_items '{norm_id}' "
                        f"(already added by {creative_item_owner[norm_id]})"
                    )
                    continue
                creative_item_owner[norm_id] = src_name
                creative_items.setdefault(cat, []).append(norm_id)

        # 4. lang_en & lang_it
        for field_name, target_map, owner_map in (
            ("lang_en", frag_lang_en, frag_lang_en_owner),
            ("lang_it", frag_lang_it, frag_lang_it_owner),
        ):
            raw_lang = doc.get(field_name)
            if raw_lang is None:
                continue
            if not isinstance(raw_lang, dict):
                ctx.error(f"{src_name}: '{field_name}' must be a JSON object")
                continue
            for k, v in raw_lang.items():
                if not isinstance(k, str) or not isinstance(v, str):
                    ctx.error(f"{src_name}: '{field_name}' entries must map string -> string (key={k!r})")
                    continue
                if k in target_map and target_map[k] != v:
                    ctx.error(
                        f"{src_name}: conflicting '{field_name}' key '{k}' "
                        f"(already set by {owner_map[k]} to {target_map[k]!r}, got {v!r})"
                    )
                    continue
                target_map[k] = v
                owner_map[k] = src_name

        # Per-fragment lang parity check for early, pinpointed diagnostics
        if isinstance(doc.get("lang_en"), dict) or isinstance(doc.get("lang_it"), dict):
            en_keys = set((doc.get("lang_en") or {}).keys()) if isinstance(doc.get("lang_en"), dict) else set()
            it_keys = set((doc.get("lang_it") or {}).keys()) if isinstance(doc.get("lang_it"), dict) else set()
            missing_it = sorted(en_keys - it_keys)
            missing_en = sorted(it_keys - en_keys)
            if missing_it:
                msg = f"{src_name}: lang_en keys missing from lang_it ({len(missing_it)}): {missing_it[:5]}"
                ctx.error(msg)
            if missing_en:
                msg = f"{src_name}: lang_it keys missing from lang_en ({len(missing_en)}): {missing_en[:5]}"
                ctx.error(msg)

        # 5. tags
        raw_tags = doc.get("tags")
        if raw_tags is not None:
            if not isinstance(raw_tags, dict):
                ctx.error(f"{src_name}: 'tags' must be an object mapping tag_key -> list")
            else:
                for raw_tkey, raw_vals in raw_tags.items():
                    parsed = parse_tag_key(str(raw_tkey), src_name, ctx)
                    if parsed is None:
                        continue
                    if not isinstance(raw_vals, list):
                        ctx.error(f"{src_name}: tags['{raw_tkey}'] must be a list")
                        continue
                    bucket = frag_tags.setdefault(parsed, [])
                    seen_set = frag_tag_seen.setdefault(parsed, set())
                    for tv in raw_vals:
                        if isinstance(tv, str):
                            clean_val: Any = tv.strip()
                            check_id = clean_val[1:] if clean_val.startswith("#") else clean_val
                            if not RESOURCE_LOC_RE.match(check_id):
                                ctx.error(f"{src_name}: invalid tag value '{tv}' in '{raw_tkey}'")
                                continue
                        elif isinstance(tv, dict) and isinstance(tv.get("id"), str):
                            clean_id = tv["id"].strip()
                            check_id = clean_id[1:] if clean_id.startswith("#") else clean_id
                            if not RESOURCE_LOC_RE.match(check_id):
                                ctx.error(f"{src_name}: invalid tag object id '{clean_id}' in '{raw_tkey}'")
                                continue
                            clean_val = {"id": clean_id, "required": bool(tv.get("required", True))}
                        else:
                            ctx.error(f"{src_name}: unsupported tag entry {tv!r} in '{raw_tkey}'")
                            continue
                        ident = tag_value_identity(clean_val)
                        if ident not in seen_set:
                            seen_set.add(ident)
                            bucket.append(clean_val)

        # 5b. Optional Wave 2 sugar: structure_biome_tags & structure_tags
        for sugar_field, default_prefix in (
            ("structure_biome_tags", "worldgen/biome/has_structure/"),
            ("structure_tags", "worldgen/structure/"),
        ):
            raw_sugar = doc.get(sugar_field)
            if raw_sugar is None:
                continue
            if not isinstance(raw_sugar, dict):
                ctx.error(f"{src_name}: '{sugar_field}' must be an object mapping tag_name -> list")
                continue
            for raw_name, raw_vals in raw_sugar.items():
                tname = str(raw_name).strip().lstrip("#")
                if ":" in tname:
                    full_key = tname
                elif tname.startswith("worldgen/"):
                    full_key = f"{MOD_ID}:{tname}"
                elif sugar_field == "structure_biome_tags" and (
                    tname.startswith("has_structure/") or tname.startswith("is_")
                ):
                    full_key = f"{MOD_ID}:worldgen/biome/{tname}"
                else:
                    full_key = f"{MOD_ID}:{default_prefix}{tname}"
                parsed = parse_tag_key(full_key, src_name, ctx)
                if parsed is None:
                    continue
                if not isinstance(raw_vals, list):
                    ctx.error(f"{src_name}: {sugar_field}['{raw_name}'] must be a list")
                    continue
                bucket = frag_tags.setdefault(parsed, [])
                seen_set = frag_tag_seen.setdefault(parsed, set())
                for tv in raw_vals:
                    if isinstance(tv, str):
                        clean_val = tv.strip()
                        if ":" not in clean_val and not clean_val.startswith("#"):
                            clean_val = f"{MOD_ID}:{clean_val}"
                        check_id = clean_val[1:] if clean_val.startswith("#") else clean_val
                        if not RESOURCE_LOC_RE.match(check_id):
                            ctx.error(f"{src_name}: invalid tag value '{tv}' in {sugar_field}['{raw_name}']")
                            continue
                    elif isinstance(tv, dict) and isinstance(tv.get("id"), str):
                        clean_id = tv["id"].strip()
                        check_id = clean_id[1:] if clean_id.startswith("#") else clean_id
                        if not RESOURCE_LOC_RE.match(check_id):
                            ctx.error(f"{src_name}: invalid tag object id '{clean_id}' in {sugar_field}['{raw_name}']")
                            continue
                        clean_val = {"id": clean_id, "required": bool(tv.get("required", True))}
                    else:
                        ctx.error(f"{src_name}: unsupported tag entry {tv!r} in {sugar_field}['{raw_name}']")
                        continue
                    ident = tag_value_identity(clean_val)
                    if ident not in seen_set:
                        seen_set.add(ident)
                        bucket.append(clean_val)

        # 6. biome_entries
        raw_biomes = doc.get("biome_entries")
        if raw_biomes is not None:
            if not isinstance(raw_biomes, list):
                ctx.error(f"{src_name}: 'biome_entries' must be a list")
            else:
                for b_raw in raw_biomes:
                    b_clean = validate_biome_entry(b_raw, src_name, ctx)
                    if b_clean is None:
                        continue
                    bid = b_clean["biome"]
                    if bid in frag_biomes:
                        ctx.error(
                            f"{src_name}: duplicate biome_entries ID '{bid}' "
                            f"(already declared in {frag_biome_owner[bid]})"
                        )
                        continue
                    frag_biomes[bid] = b_clean
                    frag_biome_owner[bid] = src_name

        # 7. sounds_extra
        raw_sounds = doc.get("sounds_extra")
        if raw_sounds is not None:
            if not isinstance(raw_sounds, dict):
                ctx.error(f"{src_name}: 'sounds_extra' must be an object mapping event_id -> sound_spec")
            else:
                for s_key, s_spec in raw_sounds.items():
                    if not isinstance(s_key, str) or not re.match(r"^[a-z0-9_./-]+$", s_key):
                        ctx.error(f"{src_name}: invalid sounds_extra event key '{s_key}'")
                        continue
                    if not isinstance(s_spec, dict):
                        ctx.error(f"{src_name}: sounds_extra['{s_key}'] must be an object")
                        continue
                    if s_key in frag_sounds:
                        ctx.error(
                            f"{src_name}: duplicate sounds_extra event '{s_key}' "
                            f"(already declared in {frag_sound_owner[s_key]})"
                        )
                        continue
                    subtitle = s_spec.get("subtitle")
                    expected_sub = f"subtitles.{MOD_ID}.{s_key}"
                    if not isinstance(subtitle, str) or not subtitle.strip():
                        ctx.error(
                            f"{src_name}: sounds_extra['{s_key}'] missing non-empty 'subtitle' "
                            f"(required by SoundscapeIntegrityTest)"
                        )
                    elif subtitle != expected_sub:
                        ctx.warn(
                            f"{src_name}: sounds_extra['{s_key}'] subtitle '{subtitle}' != '{expected_sub}' "
                            f"(required by LatexAdvancementsAndAudioTest & SoundscapeIntegrityTest)"
                        )
                    sounds_list = s_spec.get("sounds")
                    if not isinstance(sounds_list, list) or not sounds_list:
                        ctx.error(f"{src_name}: sounds_extra['{s_key}'] must contain non-empty 'sounds' list")
                        continue
                    for s_item in sounds_list:
                        if isinstance(s_item, str):
                            s_name = s_item
                            vol = 1.0
                            atten = 16
                            ctx.warn(
                                f"{src_name}: sounds_extra['{s_key}'] uses bare string '{s_item}'; "
                                f"SoundBalanceRegressionTest requires explicit object with volume & attenuation_distance"
                            )
                        elif isinstance(s_item, dict) and isinstance(s_item.get("name"), str):
                            s_name = s_item["name"]
                            vol = float(s_item.get("volume", 1.0))
                            atten = int(s_item.get("attenuation_distance", 16))
                        else:
                            ctx.error(f"{src_name}: invalid sound element in sounds_extra['{s_key}']: {s_item!r}")
                            continue
                        if vol > 1.0 or vol < 0.0:
                            ctx.error(
                                f"{src_name}: sounds_extra['{s_key}'] volume {vol} out of range [0.0, 1.0]"
                            )
                        elif vol < 0.15 or vol > 0.90:
                            ctx.warn(
                                f"{src_name}: sounds_extra['{s_key}'] volume {vol} outside calibrated [0.15, 0.90] "
                                f"(SoundBalanceRegressionTest)"
                            )
                        if atten < 8 or atten > 32:
                            ctx.warn(
                                f"{src_name}: sounds_extra['{s_key}'] attenuation_distance {atten} outside [8, 32] "
                                f"(SoundBalanceRegressionTest)"
                            )
                        if s_name.startswith(f"{MOD_ID}:"):
                            rel_ogg = s_name[len(MOD_ID) + 1 :] + ".ogg"
                            ogg_path = assets_root / "sounds" / rel_ogg
                            if not ogg_path.is_file():
                                ctx.warn(
                                    f"{src_name}: sounds_extra['{s_key}'] references missing OGG "
                                    f"assets/{MOD_ID}/sounds/{rel_ogg}"
                                )
                    frag_sounds[s_key] = s_spec
                    frag_sound_owner[s_key] = src_name

    # Validate format-specifier parity across all fragment lang entries
    for key in sorted(set(frag_lang_en.keys()) & set(frag_lang_it.keys())):
        ph_en = extract_format_placeholders(frag_lang_en[key])
        ph_it = extract_format_placeholders(frag_lang_it[key])
        if ph_en != ph_it:
            ctx.error(
                f"Lang placeholder mismatch for '{key}': en_us={ph_en} vs it_it={ph_it} "
                f"(from {frag_lang_en_owner.get(key)})"
            )

    # ------------------------------------------------------------------
    # Apply / validate merges against workspace target files
    # ------------------------------------------------------------------

    # A. Generated Java files (always deterministic from fragments; valid with 0 fragments)
    write_text_if_changed(
        java_v3_root / "ModV3Bootstrap.java",
        generate_mod_v3_bootstrap_java(bootstrap_modules),
        ctx,
    )
    write_text_if_changed(
        java_v3_root / "client" / "ModV3ClientBootstrap.java",
        generate_mod_v3_client_bootstrap_java(client_modules),
        ctx,
    )
    write_text_if_changed(
        java_v3_root / "ModV3CreativeEntries.java",
        generate_mod_v3_creative_entries_java(creative_items),
        ctx,
    )

    # B. Lang files: en_us.json & it_it.json
    en_path = assets_root / "lang" / "en_us.json"
    it_path = assets_root / "lang" / "it_it.json"
    base_en: dict[str, str] = read_json_no_bom(en_path, ctx) if en_path.is_file() else {}
    base_it: dict[str, str] = read_json_no_bom(it_path, ctx) if it_path.is_file() else {}

    prev_en_keys = set(prev_manifest.get("lang_en_keys", []))
    prev_it_keys = set(prev_manifest.get("lang_it_keys", []))

    merged_en = {k: v for k, v in base_en.items() if k not in prev_en_keys or k in frag_lang_en}
    merged_it = {k: v for k, v in base_it.items() if k not in prev_it_keys or k in frag_lang_it}

    for k, v in frag_lang_en.items():
        if k in merged_en and k not in prev_en_keys and merged_en[k] != v:
            ctx.warn(
                f"Fragment {frag_lang_en_owner[k]} overrides pre-existing base en_us key '{k}'"
            )
        merged_en[k] = v
    for k, v in frag_lang_it.items():
        if k in merged_it and k not in prev_it_keys and merged_it[k] != v:
            ctx.warn(
                f"Fragment {frag_lang_it_owner[k]} overrides pre-existing base it_it key '{k}'"
            )
        merged_it[k] = v

    if set(merged_en.keys()) != set(merged_it.keys()):
        only_en = sorted(set(merged_en.keys()) - set(merged_it.keys()))
        only_it = sorted(set(merged_it.keys()) - set(merged_en.keys()))
        ctx.error(
            f"Merged en_us.json / it_it.json key parity broken! "
            f"only_in_en={len(only_en)} {only_en[:5]}, only_in_it={len(only_it)} {only_it[:5]}"
        )

    if frag_lang_en or prev_en_keys:
        write_json_if_changed(en_path, merged_en, ctx, sort_keys=True)
    if frag_lang_it or prev_it_keys:
        write_json_if_changed(it_path, merged_it, ctx, sort_keys=True)

    # Auto-mirror standard vanilla building/wood block tags into their 1:1 minecraft:item/<name> counterparts
    for (ns, rel), vals in list(frag_tags.items()):
        if ns == "minecraft" and rel.startswith("block/"):
            tag_name = rel[len("block/") :]
            if tag_name in MIRRORED_VANILLA_BLOCK_TO_ITEM_TAGS:
                item_key = ("minecraft", f"item/{tag_name}")
                bucket = frag_tags.setdefault(item_key, [])
                seen_set = frag_tag_seen.setdefault(item_key, set())
                for v in vals:
                    ident = tag_value_identity(v)
                    if ident not in seen_set:
                        seen_set.add(ident)
                        bucket.append(v)

    # C. Tags: data/<ns>/tags/<type>/<path>.json
    prev_tags_map: dict[str, list[str]] = prev_manifest.get("tags", {})
    all_tag_keys = sorted(
        set(frag_tags.keys())
        | {
            tuple(k.split(":", 1))
            for k in prev_tags_map.keys()
            if ":" in k
        }
    )
    new_tags_manifest: dict[str, list[str]] = {}
    for ns, rel in all_tag_keys:
        manifest_tag_key = f"{ns}:{rel}"
        tag_file = data_root / ns / "tags" / (rel + ".json")
        prev_ids = set(prev_tags_map.get(manifest_tag_key, []))
        new_entries = frag_tags.get((ns, rel), [])
        new_ids = {tag_value_identity(e) for e in new_entries}

        if tag_file.is_file():
            tag_doc = read_json_no_bom(tag_file, ctx)
            if not isinstance(tag_doc, dict):
                ctx.error(f"Existing tag file {tag_file.as_posix()} is not a JSON object")
                continue
            existing_vals = list(tag_doc.get("values", []))
            replace_flag = bool(tag_doc.get("replace", False))
        else:
            existing_vals = []
            replace_flag = False

        # Preserve all base entries, drop only stale previously-merged fragment entries
        kept_vals: list[Any] = []
        kept_ids: set[str] = set()
        for ev in existing_vals:
            ev_id = tag_value_identity(ev)
            if ev_id in prev_ids and ev_id not in new_ids:
                continue
            if ev_id not in kept_ids:
                kept_ids.add(ev_id)
                kept_vals.append(ev)

        # Append new fragment entries in deterministic sorted order
        sorted_new = sorted(new_entries, key=tag_value_identity)
        for nv in sorted_new:
            nv_id = tag_value_identity(nv)
            if nv_id not in kept_ids:
                kept_ids.add(nv_id)
                kept_vals.append(nv)

        if kept_vals or tag_file.is_file():
            write_json_if_changed(
                tag_file,
                {"replace": replace_flag, "values": kept_vals},
                ctx,
                sort_keys=False,
            )
        if new_entries:
            new_tags_manifest[manifest_tag_key] = sorted(new_ids)

    # D. Biome entries -> data/latexcraft/dimension/latex_dimension.json
    dim_path = data_root / MOD_ID / "dimension" / "latex_dimension.json"
    prev_biome_ids = set(prev_manifest.get("biome_ids", []))
    new_biome_manifest: list[str] = sorted(frag_biomes.keys())
    if not ctx.skip_biomes and (frag_biomes or prev_biome_ids):
        if not dim_path.is_file():
            ctx.error(f"Missing dimension file: {dim_path.as_posix()}")
        else:
            dim_doc = read_json_no_bom(dim_path, ctx)
            biomes_list = (
                dim_doc.get("generator", {})
                .get("biome_source", {})
                .get("biomes")
            )
            if not isinstance(biomes_list, list):
                ctx.error(f"Unexpected structure in {dim_path.as_posix()} (missing generator.biome_source.biomes)")
            else:
                updated_biomes: list[dict[str, Any]] = []
                present_ids: set[str] = set()
                for existing_b in biomes_list:
                    bid = existing_b.get("biome")
                    if bid in prev_biome_ids and bid not in frag_biomes:
                        # Removed from fragments; drop cleanly
                        continue
                    if bid in frag_biomes and ctx.force_biome_params:
                        updated_biomes.append(frag_biomes[bid])
                    else:
                        # Preserves base 12 biomes AND lc1-wg-noise-cav router optimizations
                        updated_biomes.append(existing_b)
                    if isinstance(bid, str):
                        present_ids.add(bid)

                for bid in sorted(frag_biomes.keys()):
                    if bid not in present_ids:
                        updated_biomes.append(frag_biomes[bid])
                        present_ids.add(bid)

                dim_doc["generator"]["biome_source"]["biomes"] = updated_biomes
                write_json_if_changed(dim_path, dim_doc, ctx, sort_keys=False)

    # E. sounds_extra -> assets/latexcraft/sounds.json (NEVER clobber lc1-sound-fix base entries!)
    sounds_path = assets_root / "sounds.json"
    prev_sound_keys = set(prev_manifest.get("sounds_extra_keys", []))
    new_sound_manifest: list[str] = []
    if frag_sounds or prev_sound_keys:
        if not sounds_path.is_file():
            ctx.error(f"Missing sounds.json: {sounds_path.as_posix()}")
        else:
            sounds_doc: dict[str, Any] = read_json_no_bom(sounds_path, ctx)
            merged_sounds: dict[str, Any] = {}
            for k, v in sounds_doc.items():
                if k in prev_sound_keys and k not in frag_sounds:
                    continue
                merged_sounds[k] = v

            for s_key in sorted(frag_sounds.keys()):
                s_spec = frag_sounds[s_key]
                # Check subtitle presence in merged lang maps
                sub_key = s_spec.get("subtitle")
                if isinstance(sub_key, str) and sub_key and sub_key not in merged_en:
                    ctx.warn(
                        f"{frag_sound_owner[s_key]}: sounds_extra['{s_key}'] subtitle '{sub_key}' "
                        f"not found in en_us.json"
                    )
                if s_key in sounds_doc and s_key not in prev_sound_keys:
                    # Strictly protect existing base entries owned by lc1-sound-fix
                    ctx.error(
                        f"{frag_sound_owner[s_key]}: sounds_extra['{s_key}'] collides with an existing "
                        f"base sounds.json entry (owned by lc1-sound-fix); refusing to overwrite!"
                    )
                    continue
                merged_sounds[s_key] = s_spec
                new_sound_manifest.append(s_key)

            write_json_if_changed(sounds_path, merged_sounds, ctx, sort_keys=False)

    # F. Update manifest (only when writing and no fatal errors)
    new_manifest = {
        "schema_version": 1,
        "fragments": [p.name for p in fragment_paths],
        "lang_en_keys": sorted(frag_lang_en.keys()),
        "lang_it_keys": sorted(frag_lang_it.keys()),
        "sounds_extra_keys": sorted(new_sound_manifest),
        "biome_ids": new_biome_manifest,
        "tags": new_tags_manifest,
    }
    if not ctx.errors and not (ctx.strict and ctx.warnings):
        if fragment_paths or ctx.manifest_path.is_file():
            write_json_if_changed(ctx.manifest_path, new_manifest, ctx, sort_keys=True)

    return {
        "fragments_count": len(fragment_paths),
        "fragments": [p.name for p in fragment_paths],
        "bootstrap_modules": len(bootstrap_modules),
        "client_modules": len(client_modules),
        "creative_tab_items": sum(len(v) for v in creative_items.values()),
        "lang_en_keys": len(frag_lang_en),
        "lang_it_keys": len(frag_lang_it),
        "tags_touched": len(frag_tags),
        "biome_entries": len(frag_biomes),
        "sounds_extra": len(frag_sounds),
        "written_files": ctx.written_files,
        "unchanged_files": ctx.unchanged_files,
        "warnings": ctx.warnings,
        "errors": ctx.errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic LatexCraft V3 fragment merger (tools/v3_fragments/*.json)."
    )
    parser.add_argument(
        "--mod-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to port/mods-src/latexcraft (defaults to script parent directory).",
    )
    parser.add_argument(
        "--fragments-dir",
        type=Path,
        default=None,
        help="Override fragments directory (defaults to <mod-root>/tools/v3_fragments).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate fragments and target invariants without writing any files.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview files that would be updated without writing.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings (e.g., missing OGG or duplicate entries) as fatal errors.",
    )
    parser.add_argument(
        "--skip-biomes",
        action="store_true",
        help="Skip merging biome_entries into latex_dimension.json (defer to build_62_biome_router.py).",
    )
    parser.add_argument(
        "--force-biome-params",
        action="store_true",
        help="Overwrite existing fragment biome parameters in latex_dimension.json.",
    )
    parser.add_argument(
        "--json-summary",
        type=Path,
        default=None,
        help="Optional path to write machine-readable merge summary JSON.",
    )
    args = parser.parse_args(argv)

    mod_root = args.mod_root.resolve()
    fragments_dir = (args.fragments_dir or (mod_root / "tools" / "v3_fragments")).resolve()
    manifest_path = mod_root / "tools" / ".v3_merge_manifest.json"

    ctx = MergeContext(
        mod_root=mod_root,
        fragments_dir=fragments_dir,
        manifest_path=manifest_path,
        dry_run=args.dry_run,
        check_only=args.check,
        strict=args.strict,
        skip_biomes=args.skip_biomes,
        force_biome_params=args.force_biome_params,
    )

    summary = run_merge(ctx)

    if args.json_summary is not None:
        args.json_summary.parent.mkdir(parents=True, exist_ok=True)
        args.json_summary.write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    mode = "CHECK" if ctx.check_only else ("DRY-RUN" if ctx.dry_run else "MERGE")
    print(
        f"[v3-merge:{mode}] fragments={summary['fragments_count']} "
        f"boot={summary['bootstrap_modules']} client={summary['client_modules']} "
        f"creative={summary['creative_tab_items']} lang={summary['lang_en_keys']}/{summary['lang_it_keys']} "
        f"tags={summary['tags_touched']} biomes={summary['biome_entries']} sounds={summary['sounds_extra']}"
    )
    if summary["written_files"]:
        verb = "would write" if (ctx.check_only or ctx.dry_run) else "wrote"
        print(f"[v3-merge:{mode}] {verb} {len(summary['written_files'])} file(s): " + ", ".join(summary["written_files"]))
    for w in ctx.warnings:
        print(f"[v3-merge:WARN] {w}", file=sys.stderr)
    for e in ctx.errors:
        print(f"[v3-merge:ERROR] {e}", file=sys.stderr)

    if ctx.errors or (ctx.strict and ctx.warnings):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
