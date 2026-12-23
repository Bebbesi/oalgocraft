#!/usr/bin/env python3
"""Deterministic, idempotent patcher for MC 26.4 underwater sky/fog corruption
(most visibly manifested in Biomes O' Plenty Wasteland with shaders OFF).

Root causes fixed:
  1. --target iris (iris-neoforge-1.12.5+mc26.4.1.jar, preserves #272 & #312):
     - net/irisshaders/iris/mixin/MixinLevelRenderer_Sky.preRenderSky(CallbackInfo)
       injects into LevelRenderer.lambda$addSkyPass$0 at INVOKE SkyRenderer.prepare(...)
       and calls ci.cancel() whenever Iris.getCurrentPack().isEmpty() (shaders OFF)
       and camera.getFogType() != FogType.NONE (which matches FogType.WATER!).
     - In MC 26.4, cancelling lambda$addSkyPass$0 at SkyRenderer.prepare() aborts
       BEFORE CommandEncoder.createRenderPass("sky", ..., Optional.of(fogColor))
       clears targets.sky. As a result, targets.sky (SkySampler) remains frozen on
       the stale above-water sky texture (pale grey-white #dbddc1 in Wasteland),
       causing MC 26.4 IMPROVED_FOG (terrain.fsh), blitSky, and Distant Horizons
       underwater LODs to render a bright stale sky ring behind a sharp floating
       blocky LOD horizon wall, and suppressing MC 26.4's underwater sky occluder.
     - Fix (ClassWriter.COMPUTE_MAXS only, ZERO COMPUTE_FRAMES):
       Make MixinLevelRenderer_Sky.preRenderSky(CallbackInfo) a clean no-op RETURN
       so MC 26.4's own LevelRenderer.shouldRenderSky() & lambda$addSkyPass$0 clear
       and render targets.sky properly underwater when shaders are OFF (zero effect
       when shaders are ON, since preRenderSky already returned immediately when
       Iris.getCurrentPack() was non-empty).
  2. --target glitchcore (GlitchCore-Suite-26.4.jar):
     - data/biomesoplenty/worldgen/biome/wasteland.json sets
       "minecraft:visual/water_fog_color": "#0c0c03" (RGB 12, 12, 3).
     - MC 26.4 FogRenderer.computeFogColor normalizes non-zero water_fog_color by
       1.0 / max(r, g, b) (= 255 / 12 = 21.25x) as LocalPlayer.getWaterVision()
       ramps 0 -> 1, amplifying #0c0c03 into blinding radioactive neon yellow
       #FFFF40 (RGB 255, 255, 64).
     - Fix: update wasteland.json water_fog_color "#0c0c03" -> "#222119" (matching
       vanilla swamp #232317 chroma while preserving Wasteland's dark murky
       olive-brown tone so underwater vision adapts cleanly to dusty olive haze).

Strict precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

IRIS_TARGET_CLASS = "net/irisshaders/iris/mixin/MixinLevelRenderer_Sky.class"
WASTELAND_BIOME_JSON = "data/biomesoplenty/worldgen/biome/wasteland.json"
WASTELAND_OLD_COLOR = "#0c0c03"
WASTELAND_NEW_COLOR = "#222119"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21IrisUnderwaterSkyPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String REL = "net/irisshaders/iris/mixin/MixinLevelRenderer_Sky.class";
    static final String CI_DESC = "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;";
    static final String PRE_RENDER_DESC = "(" + CI_DESC + ")V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21IrisUnderwaterSkyPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Path src = inDir.resolve(REL);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + REL);
            System.exit(RC_PRECOND_FAIL);
        }

        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if ("preRenderSky".equals(cand.name) && PRE_RENDER_DESC.equals(cand.desc)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            System.err.println("PRECOND_FAIL: MixinLevelRenderer_Sky.preRenderSky(CallbackInfo)V missing");
            System.exit(RC_PRECOND_FAIL);
        }

        // Collect real instructions (ignoring labels, line numbers, frames)
        List<AbstractInsnNode> realInsns = new ArrayList<>();
        boolean hasGetCurrentPack = false;
        boolean hasGetFogType = false;
        boolean hasCancel = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) continue;
            realInsns.add(n);
            if (n instanceof MethodInsnNode mi) {
                if ("net/irisshaders/iris/Iris".equals(mi.owner) && "getCurrentPack".equals(mi.name)) hasGetCurrentPack = true;
                if ("net/minecraft/client/Camera".equals(mi.owner) && "getFogType".equals(mi.name)) hasGetFogType = true;
                if ("org/spongepowered/asm/mixin/injection/callback/CallbackInfo".equals(mi.owner) && "cancel".equals(mi.name)) hasCancel = true;
            }
        }

        // Already patched state: single RETURN instruction
        if (realInsns.size() == 1 && realInsns.get(0).getOpcode() == Opcodes.RETURN) {
            if (checkOnly) {
                System.out.println("CHECK_OK: iris MixinLevelRenderer_Sky.preRenderSky already patched");
            }
            System.exit(RC_OK);
        }

        // Strict precondition on unpatched bytecode
        if (!hasGetCurrentPack || !hasGetFogType || !hasCancel) {
            System.err.println("PRECOND_FAIL: unexpected preRenderSky body pack=" + hasGetCurrentPack + " fog=" + hasGetFogType + " cancel=" + hasCancel + " realInsns=" + realInsns.size());
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: iris MixinLevelRenderer_Sky.preRenderSky");
            System.exit(RC_NEEDS_PATCH);
        }

        // Replace body with clean no-op RETURN (zero frames needed)
        InsnList noop = new InsnList();
        noop.add(new InsnNode(Opcodes.RETURN));
        m.instructions = noop;
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = null;

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        System.exit(RC_OK);
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    for env_var in ("OALGO_ASM_DIR", "ASM_LIB_DIR"):
        env_dir = os.environ.get(env_var)
        if env_dir:
            candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set OALGO_ASM_DIR / ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def patch_iris(src_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(src_jar, "r") as zin:
        if IRIS_TARGET_CLASS not in zin.namelist():
            print(f"PRECOND_FAIL: missing {IRIS_TARGET_CLASS} in {src_jar}", file=sys.stderr)
            return 2
        cls_bytes = zin.read(IRIS_TARGET_CLASS)

    asm_cp = find_asm_classpath(asm_dir)
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_iris_sky_patch_") as td:
        work_dir = pathlib.Path(td)
        in_dir = work_dir / "in"
        out_dir = work_dir / "out"
        cls_dir = work_dir / "classes"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()

        in_file = in_dir / IRIS_TARGET_CLASS
        in_file.parent.mkdir(parents=True, exist_ok=True)
        in_file.write_bytes(cls_bytes)

        java_src = work_dir / "V21IrisUnderwaterSkyPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        cproc = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(java_src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            sys.stderr.write(cproc.stdout)
            sys.stderr.write(cproc.stderr)
            raise RuntimeError(f"javac failed with rc={cproc.returncode}")

        mode = "check" if check_only else "apply"
        proc = subprocess.run(
            [java, "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "V21IrisUnderwaterSkyPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if check_only or proc.returncode != 0:
            return proc.returncode

        patched = out_dir / IRIS_TARGET_CLASS
        if patched.is_file():
            rewrite_jar_deterministic(src_jar, out_jar, {IRIS_TARGET_CLASS: patched.read_bytes()})
        elif out_jar != src_jar:
            shutil.copy2(src_jar, out_jar)

        print(f"PATCH_OK: target=iris jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
        return 0


def patch_glitchcore(src_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool) -> int:
    with zipfile.ZipFile(src_jar, "r") as zin:
        if WASTELAND_BIOME_JSON not in zin.namelist():
            print(f"PRECOND_FAIL: missing {WASTELAND_BIOME_JSON} in {src_jar}", file=sys.stderr)
            return 2
        raw_text = zin.read(WASTELAND_BIOME_JSON).decode("utf-8")

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        print(f"PRECOND_FAIL: invalid JSON in {WASTELAND_BIOME_JSON}: {exc}", file=sys.stderr)
        return 2

    attrs = data.get("attributes")
    if not isinstance(attrs, dict):
        print(f"PRECOND_FAIL: missing attributes object in {WASTELAND_BIOME_JSON}", file=sys.stderr)
        return 2

    cur_color = attrs.get("minecraft:visual/water_fog_color")
    if cur_color == WASTELAND_NEW_COLOR:
        if check_only:
            print(f"CHECK_OK: glitchcore {WASTELAND_BIOME_JSON} already uses {WASTELAND_NEW_COLOR}")
            return 0
        if out_jar != src_jar:
            shutil.copy2(src_jar, out_jar)
        print(f"PATCH_OK: target=glitchcore (already patched) jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
        return 0

    if cur_color != WASTELAND_OLD_COLOR:
        print(
            f"PRECOND_FAIL: unexpected water_fog_color={cur_color!r} in {WASTELAND_BIOME_JSON} "
            f"(expected {WASTELAND_OLD_COLOR!r} or {WASTELAND_NEW_COLOR!r})",
            file=sys.stderr,
        )
        return 2

    if check_only:
        print(f"CHECK_NEEDS_PATCH: glitchcore {WASTELAND_BIOME_JSON} water_fog_color={cur_color}")
        return 1

    old_snippet = f'"minecraft:visual/water_fog_color": "{WASTELAND_OLD_COLOR}"'
    new_snippet = f'"minecraft:visual/water_fog_color": "{WASTELAND_NEW_COLOR}"'
    if raw_text.count(old_snippet) != 1:
        print(f"PRECOND_FAIL: expected exact 1 occurrence of {old_snippet} in {WASTELAND_BIOME_JSON}", file=sys.stderr)
        return 2

    new_text = raw_text.replace(old_snippet, new_snippet, 1)
    # Validate resulting JSON parses cleanly and reflects the exact color change
    parsed = json.loads(new_text)
    if parsed.get("attributes", {}).get("minecraft:visual/water_fog_color") != WASTELAND_NEW_COLOR:
        print("PRECOND_FAIL: post-replace JSON validation failed", file=sys.stderr)
        return 2

    rewrite_jar_deterministic(src_jar, out_jar, {WASTELAND_BIOME_JSON: new_text.encode("utf-8")})
    print(f"PATCH_OK: target=glitchcore jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fix MC 26.4 underwater sky/fog corruption (Iris MixinLevelRenderer_Sky + BOP Wasteland water_fog_color)."
    )
    parser.add_argument("--target", required=True, choices=("iris", "glitchcore"), help="Target JAR profile")
    parser.add_argument("--jar", required=True, help="Path to target JAR")
    parser.add_argument("--out", default=None, help="Output JAR path (defaults to in-place --jar)")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition failed)")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    src_jar = pathlib.Path(args.jar).resolve()
    out_jar = pathlib.Path(args.out).resolve() if args.out else src_jar
    if not src_jar.is_file():
        print(f"PRECOND_FAIL: JAR not found: {src_jar}", file=sys.stderr)
        return 2

    if args.target == "iris":
        return patch_iris(src_jar, out_jar, args.check, args.asm_dir)
    return patch_glitchcore(src_jar, out_jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
