"""Static checks of the pack files, run by CI: every Python script compiles, every JSON file parses, every TOML config
parses, the mod lock has a unique, complete entry per mod, and the shaders draw translucent entities.
Usage: python scripts/ci_checks.py"""
import glob, json, os, re, sys, tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
errors = []


def files(*patterns):
    for p in patterns:
        yield from glob.glob(os.path.join(ROOT, p), recursive=True)


for f in files("scripts/*.py"):
    try:
        with open(f, encoding="utf-8") as fh:
            compile(fh.read(), f, "exec")
    except SyntaxError as e:
        errors.append(f"python: {os.path.relpath(f, ROOT)}:{e.lineno}: {e.msg}")

for f in files("scripts/*.json", "kubejs/**/*.json", "config/**/*.json", "defaultconfigs/**/*.json",
               "resourcepacks/**/*.json", "resourcepacks/**/*.mcmeta"):
    try:
        with open(f, encoding="utf-8-sig") as fh:
            text = fh.read()
        # Mod configs such as tectonic.json allow // comment lines (JSON5); drop them before parsing.
        json.loads("\n".join("" if l.lstrip().startswith("//") else l for l in text.splitlines()))
    except ValueError as e:
        errors.append(f"json: {os.path.relpath(f, ROOT)}: {e}")

for f in files("config/**/*.toml", "defaultconfigs/**/*.toml"):
    try:
        with open(f, "rb") as fh:
            tomllib.load(fh)
    except tomllib.TOMLDecodeError as e:
        errors.append(f"toml: {os.path.relpath(f, ROOT)}: {e}")

with open(os.path.join(ROOT, "scripts", "modlist.lock.json"), encoding="utf-8") as fh:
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
with open(os.path.join(ROOT, "shaders", "lib", "settings.glsl"), encoding="utf-8") as fh:
    shader_settings = fh.read()
if "\n\t#define TRANSLUCENT_ENTITIES\n" not in shader_settings:
    errors.append("shaders: lib/settings.glsl must define TRANSLUCENT_ENTITIES")

# Iris only registers a boolean #define from settings.glsl as a menu option if #ifdef/#ifndef references it.
with open(os.path.join(ROOT, "shaders", "shaders.properties"), encoding="utf-8") as fh:
    shader_props = fh.read()
bool_defines = set(re.findall(r"^(?://\s*)?#define\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", shader_settings, re.M))
shader_src = "\n".join(
    open(p, encoding="utf-8", errors="ignore").read()
    for p in files("shaders/**/*.glsl", "shaders/**/*.fsh", "shaders/**/*.vsh", "shaders/**/*.csh", "shaders/**/*.gsh")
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

# Every patch for the mod jars belongs in port/jar-patches.json. New scripts that are missing there only give a warning
# until the task tooling-require-listed-jar-patches is done.
sys.path.insert(0, os.path.join(ROOT, "port", "tools"))
import jar_patches  # noqa: E402
patch_errors, unlisted = jar_patches.problems(jar_patches.load(), jar_patches.patch_scripts())
errors += [f"port/jar-patches.json: {e}" for e in patch_errors]
for name in unlisted:
    text = f"{name} is not in port/jar-patches.json, so its fix is lost when the jar is built again. " \
           "See documentation/JAR_PATCHES.md."
    print(f"::warning file=port/tools/{name}::{text}" if os.environ.get("GITHUB_ACTIONS") else f"WARNING: {text}")

for e in errors:
    print(e)
print(f"{len(errors)} problem(s)")
sys.exit(1 if errors else 0)
