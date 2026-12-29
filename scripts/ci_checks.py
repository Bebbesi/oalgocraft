"""Static checks of the pack files, run by CI: every Python script compiles, every JSON file parses, every TOML config
parses, paired -common.toml / -local.toml configs stay in sync, ores_in_ground tags have no stone/deepslate conflicts,
the mod lock has a unique, complete entry per mod, the shaders draw translucent entities, and port/jar-patches.json is
consistent.
Usage: python scripts/ci_checks.py [--strict]"""
import argparse, glob, json, os, re, sys, tomllib
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_ore_tags  # noqa: E402

# Mods whose NeoForge 26.4 port uses ModConfig.Type.LOCAL (*-local.toml) instead of 1.21.1's *-common.toml.
# If *-common.toml disables a feature (false) without a matching *-local.toml, fresh 26.4 installs ignore the
# dead *-common.toml and generate default true values.
REQUIRED_LOCAL_CONFIG_MIRRORS = ("create_dragons_plus",)


def _flatten_toml(data: dict, prefix: str = "") -> dict:
    out = {}
    for key, val in data.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            out.update(_flatten_toml(val, full))
        else:
            out[full] = val
    return out


def check_local_common_configs(root: str = ROOT, strict_missing: bool = False) -> tuple[list[str], list[str]]:
    """Detect value mismatches between paired *-common.toml and *-local.toml configs and missing 26.4 local mirrors."""
    errors: list[str] = []
    warnings: list[str] = []
    for folder in ("config", "defaultconfigs"):
        base = Path(root) / folder
        if not base.is_dir():
            continue
        for common_path in sorted(base.rglob("*-common.toml")):
            rel_common = common_path.relative_to(root).as_posix()
            local_path = common_path.with_name(common_path.name[:-len("-common.toml")] + "-local.toml")
            rel_local = local_path.relative_to(root).as_posix()
            try:
                common_flat = _flatten_toml(tomllib.loads(common_path.read_text(encoding="utf-8")))
            except (tomllib.TOMLDecodeError, OSError):
                continue

            if local_path.is_file():
                try:
                    local_flat = _flatten_toml(tomllib.loads(local_path.read_text(encoding="utf-8")))
                except (tomllib.TOMLDecodeError, OSError):
                    continue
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


def run_checks(root: str = ROOT, strict: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    def files(*patterns):
        for p in patterns:
            yield from glob.glob(os.path.join(root, p), recursive=True)

    for f in files("scripts/*.py", "whitelistserver/*.py"):
        try:
            with open(f, encoding="utf-8") as fh:
                compile(fh.read(), f, "exec")
        except SyntaxError as e:
            errors.append(f"python: {os.path.relpath(f, root)}:{e.lineno}: {e.msg}")

    for f in files("scripts/*.json", "kubejs/**/*.json", "config/**/*.json", "defaultconfigs/**/*.json",
                   "resourcepacks/**/*.json", "resourcepacks/**/*.mcmeta"):
        try:
            with open(f, encoding="utf-8-sig") as fh:
                text = fh.read()
            # Mod configs such as tectonic.json allow // comment lines (JSON5); drop them before parsing.
            json.loads("\n".join("" if l.lstrip().startswith("//") else l for l in text.splitlines()))
        except ValueError as e:
            errors.append(f"json: {os.path.relpath(f, root)}: {e}")

    for f in files("config/**/*.toml", "defaultconfigs/**/*.toml"):
        try:
            with open(f, "rb") as fh:
                tomllib.load(fh)
        except tomllib.TOMLDecodeError as e:
            errors.append(f"toml: {os.path.relpath(f, root)}: {e}")

    cfg_errors, cfg_warnings = check_local_common_configs(root, strict_missing=strict)
    errors.extend(cfg_errors)
    warnings.extend(cfg_warnings)

    ore_errors = check_ore_tags.find_conflicts(mods_dir=None, kubejs_data_dir=Path(root) / "kubejs" / "data")
    errors.extend(ore_errors)

    lock_path = os.path.join(root, "scripts", "modlist.lock.json")
    if os.path.isfile(lock_path):
        with open(lock_path, encoding="utf-8") as fh:
            lock = json.load(fh)
        seen = set()
        for m in lock["mods"]:
            for key in ("slug", "filename", "url"):
                if not m.get(key):
                    errors.append(f"lock: {m.get('slug', '?')} has no {key}")
            if not (m.get("sha512") or m.get("sha1")):
                errors.append(f"lock: {m.get('slug', '?')} has no hash")
            if m.get("slug") in seen:
                errors.append(f"lock: {m['slug']} appears twice")
            seen.add(m.get("slug"))

    # With this option off, slimes and other translucent entities turn into cut-outs of the sky.
    shader_path = os.path.join(root, "shaders", "lib", "settings.glsl")
    if os.path.isfile(shader_path):
        with open(shader_path, encoding="utf-8") as fh:
            shader_settings = fh.read()
        if "\n\t#define TRANSLUCENT_ENTITIES\n" not in shader_settings:
            errors.append("shaders: lib/settings.glsl must define TRANSLUCENT_ENTITIES")

        # Iris only registers a boolean #define from settings.glsl as a menu option if #ifdef/#ifndef references it.
        shader_props_path = os.path.join(root, "shaders", "shaders.properties")
        if os.path.isfile(shader_props_path):
            with open(shader_props_path, encoding="utf-8") as fh:
                shader_props = fh.read()
            bool_defines = set(re.findall(r"^[ \t]*(?://\s*)?#define\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", shader_settings, re.M))
            shader_src = "\n".join(
                Path(p).read_text(encoding="utf-8", errors="ignore")
                for p in files("shaders/**/*.glsl", "shaders/**/*.fsh", "shaders/**/*.vsh",
                               "shaders/**/*.csh", "shaders/**/*.gsh")
            )
            ifdef_names = set(re.findall(r"^\s*#ifn?def\s+([A-Za-z_][A-Za-z0-9_]*)\b", shader_src, re.M))
            for line in shader_props.splitlines():
                if re.match(r"^\s*screen(\.[^=]+)?\s*=", line):
                    for tok in line.split("=", 1)[1].split():
                        if tok in bool_defines and tok not in ifdef_names:
                            errors.append(
                                f"shaders: menu option {tok} in shaders.properties has no #ifdef/#ifndef in shaders/ "
                                "(add it to lib/settings.glsl FIX SETTINGS so Iris can resolve it)"
                            )

    # Every patch for the mod jars belongs in port/jar-patches.json. Under --strict, unregistered
    # port/tools/patch_*.py scripts are hard errors so fixes cannot be silently lost on jar rebuilds.
    tools_dir = Path(root) / "port" / "tools"
    manifest_path = Path(root) / "port" / "jar-patches.json"
    if tools_dir.is_dir() and manifest_path.is_file():
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import jar_patches  # noqa: E402
        manifest = jar_patches.load(manifest_path)
        scripts_set = {p.name for p in tools_dir.glob("patch_*.py")}
        patch_errors, unlisted = jar_patches.problems(manifest, scripts_set)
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
    args = ap.parse_args(argv)
    errors, warnings = run_checks(ROOT, strict=args.strict)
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
