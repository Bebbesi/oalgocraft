#!/usr/bin/env python3
"""p3f fix for Ad Astra 26.4 (CodecRecipeCompat.getSerializer + biome spawn overlay).

Root causes:
  1. Player join disconnect (`2026-12-20-5.log.gz`, 20:43:49):
     `EncoderException: java.lang.AbstractMethodError: Method
     earth/terrarium/adastra/common/recipes/machines/AlloyingRecipe.getSerializer()
     Lnet/minecraft/world/item/crafting/RecipeSerializer; is abstract`
     during Mantle `RecipeHolderCodec` sync. All 7 `CodecRecipeCompat` recipe
     records (`AlloyingRecipe`, `CompressingRecipe`, `CryoFreezingRecipe`,
     `NasaWorkbenchRecipe`, `OxygenLoadingRecipe`, `RefiningRecipe`,
     `SpaceStationRecipe`) declare `serializer()Lnet/minecraft/world/item/crafting/RecipeSerializer;`
     but unpatched 26.4 builds omitted the concrete `getSerializer()` bridge.
  2. Dedicated server boot warnings (10x in `2026-12-20-1.log.gz`):
     `ModifiableBiomeInfo: Cannot modify spawn settings of biome
     ad_astra:<biome>, found unexpected attribute modifier OverrideModifier[]`.
     In MC 26.4 / NeoForge 26.4, `ModifiableBiomeInfo$BiomeInfo$Builder` requires
     the `minecraft:gameplay/natural_mob_spawns` biome attribute to use the
     `"overlay"` modifier (`{"argument": {...}, "modifier": "overlay"}`), matching
     vanilla `data/minecraft/worldgen/biome/*.json`. Ad Astra's 10 biome JSONs
     stored `{spawn_costs, spawns_by_category}` directly, defaulting to
     `OverrideModifier[]` and blocking NeoForge biome spawn modifiers.

  3. Client boot `ERROR` (`SimpleJsonResourceReloadListener`):
     `assets/ad_astra/patchouli_books/astrodux/ko_kr/entries/the_moon/oxygen_distributor.json`
     contains an unescaped literal TAB (`\t`) inside a JSON string (line 32),
     throwing `MalformedJsonException: Unescaped control characters` under MC 26.4
     strict JSON parsing.

Fixes (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter):
  1. For every concrete `.class` in the Ad Astra jar implementing
     `earth/terrarium/adastra/compat264/CodecRecipeCompat` that declares
     `serializer()Lnet/minecraft/world/item/crafting/RecipeSerializer;` and
     lacks a concrete `getSerializer()Lnet/minecraft/world/item/crafting/RecipeSerializer;`,
     synthesizes `public RecipeSerializer getSerializer() { return this.serializer(); }`.
     Already-hotpatched jars are detected cleanly and left untouched on Fix 1.
  2. For every `data/ad_astra/worldgen/biome/*.json` whose
     `attributes["minecraft:gameplay/natural_mob_spawns"]` is a raw spawn-settings
     object (missing `"modifier"` / `"argument"`), wraps it in
     `{"argument": <original>, "modifier": "overlay"}`.
  3. For any `assets/ad_astra/**/*.json` failing strict RFC 8259 JSON parsing
     due to unescaped control characters (specifically `oxygen_distributor.json`),
     re-parses leniently, normalizes literal tabs inside strings to spaces, and
     writes strictly valid UTF-8 JSON.

Usage:
  python -B port/tools/patch_swarm_p3f_adastra_recipes_biomes_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3f_adastra_recipes_biomes_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

MARKER_CLASS = "earth/terrarium/adastra/compat264/CodecRecipeCompat.class"
BIOME_PREFIX = "data/ad_astra/worldgen/biome/"
NMS_KEY = "minecraft:gameplay/natural_mob_spawns"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchAdAstraRecipes {
    static final String CODEC_RECIPE_COMPAT = "earth/terrarium/adastra/compat264/CodecRecipeCompat";
    static final String SER_DESC = "()Lnet/minecraft/world/item/crafting/RecipeSerializer;";

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            throw new IllegalArgumentException("Expected <check|apply> <classFile>...");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        int patched = 0;
        for (int i = 1; i < args.length; i++) {
            Path p = Path.of(args[i]);
            ClassNode cn = readClass(Files.readAllBytes(p));
            if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ABSTRACT)) != 0) {
                continue;
            }
            if (cn.interfaces == null || !cn.interfaces.contains(CODEC_RECIPE_COMPAT)) {
                continue;
            }
            MethodNode serializerMethod = null;
            MethodNode existingGetSer = null;
            for (MethodNode m : cn.methods) {
                if ("serializer".equals(m.name) && SER_DESC.equals(m.desc)
                        && (m.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) == 0) {
                    serializerMethod = m;
                }
                if ("getSerializer".equals(m.name) && SER_DESC.equals(m.desc)) {
                    existingGetSer = m;
                }
            }
            if (serializerMethod == null) {
                throw new IllegalStateException("Concrete CodecRecipeCompat missing serializer(): " + cn.name);
            }
            if (existingGetSer != null && (existingGetSer.access & Opcodes.ACC_ABSTRACT) == 0) {
                continue;
            }
            patched++;
            if (!apply) {
                continue;
            }
            if (existingGetSer != null) {
                cn.methods.remove(existingGetSer);
            }
            MethodNode bridge = new MethodNode(Opcodes.ACC_PUBLIC, "getSerializer", SER_DESC, null, null);
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bridge.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "serializer", SER_DESC, false));
            bridge.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(bridge);
            Files.write(p, writeAndVerify(cn));
        }
        System.out.println(patched);
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs: list[str] = []
    if explicit:
        dirs.append(explicit)
    if os.environ.get("ASM_DIR"):
        dirs.append(os.environ["ASM_DIR"])
    dirs.extend(DEFAULT_ASM_DIRS)

    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars: dict[str, Path] = {}
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        needed = ("core", "tree", "util", "analysis")
        if all(k in jars for k in needed):
            return os.pathsep.join(str(jars[k]) for k in needed)
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars (core/tree/util/analysis) in {dirs}")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("JAVAC") or shutil.which("javac")
    java = os.environ.get("JAVA") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    roots = [Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")]
    if os.environ.get("JAVA_HOME"):
        roots.insert(0, Path(os.environ["JAVA_HOME"]))
    for root in roots:
        if not root.is_dir():
            continue
        for bin_dir in [root / "bin", *sorted(root.glob("jdk-25*/bin"), reverse=True), *sorted(root.glob("jdk-21*/bin"), reverse=True)]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchAdAstraRecipes.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def is_adastra_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            return MARKER_CLASS in set(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc not in seen and is_adastra_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def patch_biome_json(raw: bytes) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    attrs = data.get("attributes")
    if not isinstance(attrs, dict):
        return None
    nms = attrs.get(NMS_KEY)
    if not isinstance(nms, dict):
        return None
    if "modifier" in nms and "argument" in nms:
        return None
    if "spawns_by_category" not in nms and "spawn_costs" not in nms:
        return None
    attrs[NMS_KEY] = {
        "argument": nms,
        "modifier": "overlay",
    }
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _clean_control_chars(obj: object) -> object:
    if isinstance(obj, str):
        return obj.replace("\t", " ")
    if isinstance(obj, list):
        return [_clean_control_chars(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _clean_control_chars(v) for k, v in obj.items()}
    return obj


def patch_malformed_json(raw: bytes) -> bytes | None:
    text = raw.decode("utf-8")
    try:
        json.loads(text, strict=True)
        return None
    except json.JSONDecodeError:
        parsed = json.loads(text, strict=False)
        cleaned = _clean_control_chars(parsed)
        out = (json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        json.loads(out.decode("utf-8"), strict=True)
        return out


def process_jar(jar_path: Path, java: str, cp: str, apply: bool, tmp: Path) -> int:
    recipe_entries: list[str] = []
    biome_replacements: dict[str, bytes] = {}
    json_replacements: dict[str, bytes] = {}
    extracted: list[tuple[str, Path]] = []

    sub = tmp / f"jar_{abs(hash(str(jar_path))) % 1000000}"
    sub.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as z:
        for name in z.namelist():
            if name.endswith(".class") and name != MARKER_CLASS:
                raw = z.read(name)
                if b"earth/terrarium/adastra/compat264/CodecRecipeCompat" in raw:
                    recipe_entries.append(name)
                    outp = sub / name.replace("/", "__")
                    outp.write_bytes(raw)
                    extracted.append((name, outp))
            elif name.startswith(BIOME_PREFIX) and name.endswith(".json"):
                updated = patch_biome_json(z.read(name))
                if updated is not None:
                    biome_replacements[name] = updated
            elif name.startswith("assets/ad_astra/") and name.endswith(".json"):
                updated = patch_malformed_json(z.read(name))
                if updated is not None:
                    json_replacements[name] = updated

    recipe_changes = 0
    recipe_replacements: dict[str, bytes] = {}
    if extracted:
        mode = "apply" if apply else "check"
        cmd = [java, "-cp", cp, "PatchAdAstraRecipes", mode, *(str(p) for _, p in extracted)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchAdAstraRecipes failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
        recipe_changes = int(res.stdout.strip())
        if apply and recipe_changes > 0:
            with zipfile.ZipFile(jar_path, "r") as z:
                for entry_name, cls_path in extracted:
                    new_b = cls_path.read_bytes()
                    if new_b != z.read(entry_name):
                        recipe_replacements[entry_name] = new_b

    if recipe_changes == 0 and not biome_replacements and not json_replacements:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(
            f"UNPATCHED: {jar_path} "
            f"(recipes_missing_getSerializer={recipe_changes}, "
            f"biomes_override_modifier={len(biome_replacements)}, "
            f"malformed_jsons={len(json_replacements)})"
        )
        return 1

    replacements = {**biome_replacements, **json_replacements, **recipe_replacements}
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_adastra_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(
            f"PATCHED: {jar_path} "
            f"(recipes={len(recipe_replacements)}, biomes={len(biome_replacements)}, jsons={len(json_replacements)})"
        )
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Ad Astra jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No Ad Astra 26.4 jar found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_adastra_") as td:
            java, cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
