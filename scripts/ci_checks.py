"""Static checks of the pack files, run by CI: every Python script compiles, every JSON/JSON5/JSONC file parses,
every TOML config parses, paired -common.toml / -local.toml and -server.toml / -synced.toml configs stay in sync,
ores_in_ground tags have no stone/deepslate conflicts, the mod lock has a unique, complete entry per mod, the shaders
draw translucent entities, and port/jar-patches.json is consistent.
Usage: python scripts/ci_checks.py [--strict] [--pack-only]"""
import argparse, json, os, re, sys, tomllib
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_ore_tags  # noqa: E402
import ci_coverage  # noqa: E402

# Mods whose NeoForge 26.4 port uses ModConfig.Type.LOCAL (*-local.toml) instead of 1.21.1's *-common.toml.
# If *-common.toml disables a feature (false) without a matching *-local.toml, fresh 26.4 installs ignore the
# dead *-common.toml and generate default true values.
REQUIRED_LOCAL_CONFIG_MIRRORS = ("create_dragons_plus", "guardvillagers")
_SHADER_COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
_TRANSLUCENT_RE = re.compile(r"^[ \t]*#define[ \t]+TRANSLUCENT_ENTITIES[ \t]*$", re.M)
_BOOL_DEFINE_RE = re.compile(r"^[ \t]*(?://\s*)?#define\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", re.M)
_IFDEF_RE = re.compile(r"^\s*#ifn?def\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.M)
_SCREEN_RE = re.compile(r"^\s*screen(\.[^=]+)?\s*=")


def _flatten_toml(data: dict, prefix: str = "") -> dict:
    out = {}
    for key, val in data.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            out.update(_flatten_toml(val, full))
        else:
            out[full] = val
    return out


def _walk_exts(base: Path, exts: tuple[str, ...]) -> list[Path]:
    if not base.is_dir():
        return []
    found: list[Path] = []
    for dirpath, _dirnames, filenames in os.walk(base):
        for name in filenames:
            if name.endswith(exts):
                found.append(Path(dirpath) / name)
    found.sort()
    return found


def _load_toml_file(path: Path, parsed_tomls: dict[Path, dict] | None = None) -> dict | None:
    if parsed_tomls is not None:
        return parsed_tomls.get(path)
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError):
        return None


def check_local_common_configs(
    root: str = ROOT,
    strict_missing: bool = False,
    parsed_tomls: dict[Path, dict] | None = None,
) -> tuple[list[str], list[str]]:
    """Detect value mismatches between paired *-common.toml and *-local.toml configs and missing 26.4 local mirrors."""
    errors: list[str] = []
    warnings: list[str] = []
    root_path = Path(root)
    for folder in ("config", "defaultconfigs"):
        base = root_path / folder
        if not base.is_dir():
            continue
        if parsed_tomls is not None:
            commons = sorted(p for p in parsed_tomls if p.is_relative_to(base) and p.name.endswith("-common.toml"))
        else:
            commons = sorted(base.rglob("*-common.toml"))
        for common_path in commons:
            rel_common = common_path.relative_to(root_path).as_posix()
            local_path = common_path.with_name(common_path.name[:-len("-common.toml")] + "-local.toml")
            rel_local = local_path.relative_to(root_path).as_posix()
            common_data = _load_toml_file(common_path, parsed_tomls)
            if common_data is None:
                continue
            common_flat = _flatten_toml(common_data)

            if local_path.is_file():
                local_data = _load_toml_file(local_path, parsed_tomls)
                if local_data is None:
                    continue
                local_flat = _flatten_toml(local_data)
                for key in sorted(set(common_flat) & set(local_flat)):
                    if common_flat[key] != local_flat[key]:
                        errors.append(
                            f"config-sync: {rel_local} disagrees with {rel_common} on '{key}': "
                            f"local={local_flat[key]!r} vs common={common_flat[key]!r}"
                        )
            else:
                stem = common_path.name[:-len("-common.toml")].lower()
                if stem in REQUIRED_LOCAL_CONFIG_MIRRORS and any(v is False for v in common_flat.values()):
                    msg = (
                        f"config-sync: {rel_common} disables feature flag(s) but {rel_local} is missing "
                        f"(NeoForge 26.4 reads *-local.toml and ignores *-common.toml)"
                    )
                    if strict_missing:
                        errors.append(msg)
                    else:
                        warnings.append(msg)
    return errors, warnings


def check_server_synced_configs(root: str = ROOT, parsed_tomls: dict[Path, dict] | None = None) -> list[str]:
    """Detect value mismatches between paired *-server.toml and *-synced.toml configs (NeoForge 26.4 SYNCED type)."""
    errors: list[str] = []
    root_path = Path(root)
    for folder in ("config", "defaultconfigs"):
        base = root_path / folder
        if not base.is_dir():
            continue
        if parsed_tomls is not None:
            servers = sorted(p for p in parsed_tomls if p.is_relative_to(base) and p.name.endswith("-server.toml"))
        else:
            servers = sorted(base.rglob("*-server.toml"))
        for server_path in servers:
            synced_path = server_path.with_name(server_path.name[:-len("-server.toml")] + "-synced.toml")
            if not synced_path.is_file():
                continue
            server_data = _load_toml_file(server_path, parsed_tomls)
            synced_data = _load_toml_file(synced_path, parsed_tomls)
            if server_data is None or synced_data is None:
                continue
            rel_server = server_path.relative_to(root_path).as_posix()
            rel_synced = synced_path.relative_to(root_path).as_posix()
            server_flat = _flatten_toml(server_data)
            synced_flat = _flatten_toml(synced_data)
            for key in sorted(set(server_flat) & set(synced_flat)):
                if server_flat[key] != synced_flat[key]:
                    errors.append(
                        f"config-sync: {rel_synced} disagrees with {rel_server} on '{key}': "
                        f"synced={synced_flat[key]!r} vs server={server_flat[key]!r}"
                    )
    return errors


def _check_modlist_lock(lock_path: Path) -> list[str]:
    errors: list[str] = []
    try:
        with open(lock_path, encoding="utf-8") as fh:
            lock = json.load(fh)
    except (ValueError, OSError) as e:
        return [f"lock: scripts/modlist.lock.json: {e}"]
    mods = lock.get("mods") if isinstance(lock, dict) else None
    if not isinstance(mods, list):
        return ["lock: scripts/modlist.lock.json must contain a 'mods' list"]
    seen_slugs = set()
    seen_files = set()
    for m in mods:
        slug = m.get("slug") if isinstance(m, dict) else None
        if not isinstance(m, dict):
            errors.append("lock: mod entry is not an object")
            continue
        for key in ("slug", "filename", "url"):
            if not m.get(key):
                errors.append(f"lock: {slug or '?'} has no {key}")
        sha512 = m.get("sha512")
        sha1 = m.get("sha1")
        if not (sha512 or sha1):
            errors.append(f"lock: {slug or '?'} has no hash")
        else:
            if sha512 and (not isinstance(sha512, str) or len(sha512) != 128 or not _HEX_RE.match(sha512)):
                errors.append(f"lock: {slug or '?'} has invalid sha512")
            if sha1 and (not isinstance(sha1, str) or len(sha1) != 40 or not _HEX_RE.match(sha1)):
                errors.append(f"lock: {slug or '?'} has invalid sha1")
        if slug:
            if slug in seen_slugs:
                errors.append(f"lock: {slug} appears twice")
            seen_slugs.add(slug)
        filename = m.get("filename")
        if filename:
            if filename in seen_files:
                errors.append(f"lock: filename {filename} appears twice")
            seen_files.add(filename)
    return errors


def run_checks(root: str = ROOT, strict: bool = False, pack_only: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    root_path = Path(root)

    if not pack_only:
        for folder in ("scripts", "whitelistserver"):
            base = root_path / folder
            if not base.is_dir():
                continue
            for p in sorted(base.glob("*.py")):
                rel = p.relative_to(root_path).as_posix()
                try:
                    src = p.read_text(encoding="utf-8")
                    compile(src, str(p), "exec")
                except SyntaxError as e:
                    errors.append(f"python: {rel}:{e.lineno}: {e.msg}")
                except (UnicodeDecodeError, OSError) as e:
                    errors.append(f"python: {rel}: {e}")

        for folder, exts in (
            ("scripts", (".json",)),
            ("kubejs", (".json",)),
            ("config", (".json", ".json5", ".jsonc")),
            ("defaultconfigs", (".json", ".json5", ".jsonc")),
            ("resourcepacks", (".json", ".mcmeta")),
        ):
            base = root_path / folder
            entries = sorted(base.glob("*.json")) if folder == "scripts" else _walk_exts(base, exts)
            for p in entries:
                rel = p.relative_to(root_path).as_posix()
                try:
                    text = p.read_text(encoding="utf-8-sig")
                    if p.suffix in (".json5", ".jsonc"):
                        ci_coverage.parse_json5(text)
                    else:
                        ci_coverage.loads_json_with_line_comments(text)
                except (ci_coverage.Bad, ValueError, RecursionError, OSError) as e:
                    errors.append(f"json: {rel}: {e}")

    parsed_tomls: dict[Path, dict] = {}
    for folder in ("config", "defaultconfigs"):
        for p in _walk_exts(root_path / folder, (".toml",)):
            if pack_only and not (p.name.endswith("-common.toml") or p.name.endswith("-local.toml")
                                  or p.name.endswith("-server.toml") or p.name.endswith("-synced.toml")):
                continue
            rel = p.relative_to(root_path).as_posix()
            try:
                with open(p, "rb") as fh:
                    parsed_tomls[p] = tomllib.load(fh)
            except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as e:
                if not pack_only:
                    errors.append(f"toml: {rel}: {e}")

    cfg_errors, cfg_warnings = check_local_common_configs(root, strict_missing=strict, parsed_tomls=parsed_tomls)
    errors.extend(cfg_errors)
    warnings.extend(cfg_warnings)
    errors.extend(check_server_synced_configs(root, parsed_tomls=parsed_tomls))

    ore_errors = check_ore_tags.find_conflicts(mods_dir=None, kubejs_data_dir=root_path / "kubejs" / "data")
    errors.extend(ore_errors)

    lock_path = root_path / "scripts" / "modlist.lock.json"
    if lock_path.is_file():
        errors.extend(_check_modlist_lock(lock_path))

    # With this option off, slimes and other translucent entities turn into cut-outs of the sky.
    shader_path = root_path / "shaders" / "lib" / "settings.glsl"
    if shader_path.is_file():
        shader_settings = shader_path.read_text(encoding="utf-8")
        if not _TRANSLUCENT_RE.search(shader_settings):
            errors.append("shaders: lib/settings.glsl must define TRANSLUCENT_ENTITIES")

        # Iris only registers a boolean #define from settings.glsl as a menu option if #ifdef/#ifndef references it.
        shader_props_path = root_path / "shaders" / "shaders.properties"
        if shader_props_path.is_file():
            shader_props = shader_props_path.read_text(encoding="utf-8")
            bool_defines = set(_BOOL_DEFINE_RE.findall(shader_settings))
            ifdef_names: set[str] = set()
            for p in _walk_exts(root_path / "shaders", (".glsl", ".fsh", ".vsh", ".csh", ".gsh")):
                raw = p.read_text(encoding="utf-8", errors="ignore")
                stripped = _SHADER_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), raw)
                ifdef_names.update(_IFDEF_RE.findall(stripped))
            for line in shader_props.splitlines():
                if _SCREEN_RE.match(line):
                    for tok in line.split("=", 1)[1].split():
                        if tok in bool_defines and tok not in ifdef_names:
                            errors.append(
                                f"shaders: menu option {tok} in shaders.properties has no #ifdef/#ifndef in shaders/ "
                                "(add it to lib/settings.glsl FIX SETTINGS so Iris can resolve it)"
                            )

    # Every patch for the mod jars belongs in port/jar-patches.json. Under --strict, unregistered
    # port/tools/patch_*.py scripts are hard errors so fixes cannot be silently lost on jar rebuilds.
    tools_dir = root_path / "port" / "tools"
    manifest_path = root_path / "port" / "jar-patches.json"
    if tools_dir.is_dir() and manifest_path.is_file():
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import jar_patches  # noqa: E402
        try:
            manifest = jar_patches.load(manifest_path)
            scripts_set = {p.name for p in tools_dir.glob("patch_*.py")}
            patch_errors, unlisted = jar_patches.problems(manifest, scripts_set)
        except (ValueError, KeyError, OSError) as e:
            errors.append(f"port/jar-patches.json: {e}")
        else:
            errors += [f"port/jar-patches.json: {e}" for e in patch_errors]
            for name in unlisted:
                text = (
                    f"{name} is not in port/jar-patches.json, so its fix is lost when the jar is built again. "
                    "See documentation/JAR_PATCHES.md."
                )
                if strict:
                    errors.append(f"port/tools/{name}: {text}")
                else:
                    warnings.append((f"port/tools/{name}", text))

    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--strict", action="store_true",
                    help="Fail on missing 26.4 *-local.toml mirrors and unregistered port/tools/patch_*.py scripts")
    ap.add_argument("--pack-only", action="store_true",
                    help="Skip .py/.json/.json5/.toml syntax parsing (for CI after scripts/ci_coverage.py)")
    args = ap.parse_args(argv)
    errors, warnings = run_checks(ROOT, strict=args.strict, pack_only=args.pack_only)
    for w in warnings:
        if isinstance(w, tuple):
            path_hint, text = w
            print(f"::warning file={path_hint}::{text}" if os.environ.get("GITHUB_ACTIONS") else f"WARNING: {text}")
        else:
            print(f"::warning::{w}" if os.environ.get("GITHUB_ACTIONS") else f"WARNING: {w}")
    for e in errors:
        print(e)
    print(f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
