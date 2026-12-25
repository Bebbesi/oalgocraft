#!/usr/bin/env python3
"""Deterministic, idempotent Mixin + helper patcher for Draconic-Suite-26.4.jar (MC 26.4).

Fixes Nullscape End incompatibility with Draconic Evolution Chaos Islands (#3629 / #3654):
  - Nullscape replaces `minecraft:the_end` dimension's biome_source with `minecraft:multi_noise`
    and replaces `noise_settings/end.json` with `nullscape:noise_settings/final_density` (which
    never invokes `EndIslandFunction`). As a result, Draconic's upstream `TheEndBiomeSourceMixin`
    and `EndIslandDensityFunctionMixin` never fire under Nullscape, causing Chaos Islands to
    clip into Nullscape terrain and allowing End biomes/mobs/structures to bleed into the arena.

Solution (pure additive Mixins + helper; zero collision with Worldgen-Suite-26.4.jar):
  1. Adds `com.brandon3055.draconicevolution.world.OalgoNullscapeChaosCompat`:
     - `isInChaosClearZone(chunkX, chunkZ)`: exact match to `ChaosIslandFeature.overrideBiome`
       (48-chunk / 768-block radius around nearest `chaosIslandSeparation` multiple, excl. (0,0)).
     - `shouldClearChunk(settings, pos)`: gates on `DEConfig.chaosIslandEnabled` +
       `settings.is(NoiseGeneratorSettings.END)` + `isInChaosClearZone`.
     - `findEndBiome(source)` / `wrapResolver(delegate, endBiome)`: overrides biome to
       `minecraft:the_end` inside the 48-chunk Chaos clear circle with zero overhead in
       non-End dimensions (1 volatile check + 1 null check).
  2. Adds `com.brandon3055.draconicevolution.mixin.NullscapeChaosTerrainMixin`:
     - Targets `NoiseBasedChunkGenerator.buildTerrain(6-arg)` at `HEAD` (cancellable),
       returning `CompletableFuture.completedFuture(chunk)` (matching MC 26.4's own
       `SharedConstants.debugVoidTerrain` early return) inside Chaos clear zones.
  3. Adds `com.brandon3055.draconicevolution.mixin.NullscapeChaosBiomeMixin`:
     - Targets `MultiNoiseBiomeSource.createResolver` and `createResolverForChunk` at `RETURN`,
       wrapping the returned `NoiseBiomeResolver` only when `possibleBiomes()` contains
       `minecraft:the_end`.
  4. Registers both mixins in `mixins.draconicevolution.json`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Draconic-Suite-26.4.jar")

MIXINS_JSON = "mixins.draconicevolution.json"
NEW_MIXINS = (
    "NullscapeChaosBiomeMixin",
    "NullscapeChaosTerrainMixin",
)
HELPER_ENTRY = "com/brandon3055/draconicevolution/world/OalgoNullscapeChaosCompat.class"
MIXIN_BIOME_ENTRY = "com/brandon3055/draconicevolution/mixin/NullscapeChaosBiomeMixin.class"
MIXIN_TERRAIN_ENTRY = "com/brandon3055/draconicevolution/mixin/NullscapeChaosTerrainMixin.class"
MANAGED_ENTRIES = (HELPER_ENTRY, MIXIN_BIOME_ENTRY, MIXIN_TERRAIN_ENTRY)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""package com.brandon3055.draconicevolution.world;

import com.brandon3055.brandonscore.utils.MathUtils;
import com.brandon3055.draconicevolution.DEConfig;
import net.minecraft.core.Holder;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Biomes;
import net.minecraft.world.level.biome.NoiseBiomeResolver;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;

public final class OalgoNullscapeChaosCompat {
    private static final int CLEAR_RAD_CHUNKS = 48;
    private static final long CLEAR_RAD_BLOCKS_SQ = 589824L;

    private OalgoNullscapeChaosCompat() {
    }

    public static boolean isInChaosClearZone(int chunkX, int chunkZ) {
        if (!DEConfig.chaosIslandEnabled) {
            return false;
        }
        int sep = DEConfig.chaosIslandSeparation;
        if (sep <= 0) {
            return false;
        }
        int spawnX = MathUtils.getNearestMultiple(chunkX << 4, sep) / 16;
        int spawnZ = MathUtils.getNearestMultiple(chunkZ << 4, sep) / 16;
        if (spawnX == 0 && spawnZ == 0) {
            return false;
        }
        int dx = chunkX - spawnX;
        if (dx >= CLEAR_RAD_CHUNKS || dx <= -CLEAR_RAD_CHUNKS) {
            return false;
        }
        int dz = chunkZ - spawnZ;
        if (dz >= CLEAR_RAD_CHUNKS || dz <= -CLEAR_RAD_CHUNKS) {
            return false;
        }
        long bx = (long) (dx << 4);
        long bz = (long) (dz << 4);
        return bx * bx + bz * bz < CLEAR_RAD_BLOCKS_SQ;
    }

    public static boolean shouldClearChunk(Holder<NoiseGeneratorSettings> settings, ChunkPos pos) {
        if (settings == null || pos == null || !DEConfig.chaosIslandEnabled) {
            return false;
        }
        if (!settings.is(NoiseGeneratorSettings.END)) {
            return false;
        }
        return isInChaosClearZone(pos.x(), pos.z());
    }

    public static Holder<Biome> findEndBiome(BiomeSource source) {
        if (source == null) {
            return null;
        }
        for (Holder<Biome> holder : source.possibleBiomes()) {
            if (holder != null && holder.is(Biomes.THE_END)) {
                return holder;
            }
        }
        return null;
    }

    public static NoiseBiomeResolver wrapResolver(NoiseBiomeResolver delegate, Holder<Biome> endBiome) {
        if (delegate == null || endBiome == null) {
            return delegate;
        }
        return (qx, qy, qz) -> isInChaosClearZone(qx >> 2, qz >> 2) ? endBiome : delegate.getNoiseBiome(qx, qy, qz);
    }
}
"""

JAVA_MIXIN_TERRAIN = r"""package com.brandon3055.draconicevolution.mixin;

import com.brandon3055.draconicevolution.world.OalgoNullscapeChaosCompat;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import net.minecraft.core.Holder;
import net.minecraft.server.level.WorldGenRegion;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.blending.Blender;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(NoiseBasedChunkGenerator.class)
public abstract class NullscapeChaosTerrainMixin {
    @Shadow
    @Final
    private Holder<NoiseGeneratorSettings> settings;

    @Inject(
        method = "buildTerrain(Lnet/minecraft/world/level/chunk/ChunkAccess;Lnet/minecraft/world/level/levelgen/blending/Blender;Lnet/minecraft/world/level/levelgen/RandomState;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/server/level/WorldGenRegion;Ljava/util/Set;)Ljava/util/concurrent/CompletableFuture;",
        at = @At("HEAD"),
        cancellable = true
    )
    private void oalgo$clearChaosIslandTerrain(
        ChunkAccess chunk,
        Blender blender,
        RandomState randomState,
        StructureManager structureManager,
        WorldGenRegion region,
        Set<Holder<Biome>> biomeSet,
        CallbackInfoReturnable<CompletableFuture<ChunkAccess>> cir
    ) {
        if (OalgoNullscapeChaosCompat.shouldClearChunk(this.settings, chunk.getPos())) {
            cir.setReturnValue(CompletableFuture.completedFuture(chunk));
        }
    }
}
"""

JAVA_MIXIN_BIOME = r"""package com.brandon3055.draconicevolution.mixin;

import com.brandon3055.draconicevolution.world.OalgoNullscapeChaosCompat;
import net.minecraft.core.Holder;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.NoiseBiomeResolver;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(MultiNoiseBiomeSource.class)
public abstract class NullscapeChaosBiomeMixin {
    @Unique
    private volatile boolean oalgo$checkedEnd;

    @Unique
    private Holder<Biome> oalgo$endBiome;

    @Unique
    private Holder<Biome> oalgo$getEndBiome() {
        if (!this.oalgo$checkedEnd) {
            this.oalgo$endBiome = OalgoNullscapeChaosCompat.findEndBiome((BiomeSource) (Object) this);
            this.oalgo$checkedEnd = true;
        }
        return this.oalgo$endBiome;
    }

    @Inject(
        method = "createResolver(Lnet/minecraft/world/level/biome/Climate$Sampler;)Lnet/minecraft/world/level/biome/NoiseBiomeResolver;",
        at = @At("RETURN"),
        cancellable = true
    )
    private void oalgo$wrapChaosResolver(
        Climate.Sampler sampler,
        CallbackInfoReturnable<NoiseBiomeResolver> cir
    ) {
        Holder<Biome> endBiome = this.oalgo$getEndBiome();
        if (endBiome != null) {
            cir.setReturnValue(OalgoNullscapeChaosCompat.wrapResolver(cir.getReturnValue(), endBiome));
        }
    }

    @Inject(
        method = "createResolverForChunk(Lnet/minecraft/world/level/biome/Climate$Sampler;IIIIII)Lnet/minecraft/world/level/biome/NoiseBiomeResolver;",
        at = @At("RETURN"),
        cancellable = true
    )
    private void oalgo$wrapChaosChunkResolver(
        Climate.Sampler sampler,
        int x,
        int y,
        int z,
        int width,
        int height,
        int depth,
        CallbackInfoReturnable<NoiseBiomeResolver> cir
    ) {
        Holder<Biome> endBiome = this.oalgo$getEndBiome();
        if (endBiome != null) {
            cir.setReturnValue(OalgoNullscapeChaosCompat.wrapResolver(cir.getReturnValue(), endBiome));
        }
    }
}
"""

VERIFY_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class VerifyClasses {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        int ok = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            for (int i = 1; i < args.length; i++) {
                String entry = args[i];
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new RuntimeException("Missing entry: " + entry);
                byte[] bytes;
                try (InputStream is = zf.getInputStream(ze)) {
                    bytes = is.readAllBytes();
                }
                ClassReader cr = new ClassReader(bytes);
                ClassNode cn = new ClassNode();
                cr.accept(cn, ClassReader.EXPAND_FRAMES);
                CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(System.err));
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                for (MethodNode mn : cn.methods) {
                    analyzer.analyze(cn.name, mn);
                }
                ok++;
            }
        }
        System.out.println("ASM_VERIFY_OK=" + ok);
    }
}
"""


def gradle_home() -> Path:
    env = os.environ.get("GRADLE_USER_HOME")
    return Path(env) if env else (Path.home() / ".gradle")


def find_mc_jar() -> Path:
    if env := os.environ.get("MC_26_4_JAR"):
        p = Path(env)
        if p.is_file():
            return p
    p = gradle_home() / "caches" / "fabric-loom" / "26.4" / "minecraft-merged.jar"
    if p.is_file():
        return p
    raise RuntimeError(f"Missing required MC 26.4 merged jar (checked {p}; set MC_26_4_JAR)")


def find_gradle_jar(env_var: str, rel_root: str, glob_pat: str, label: str) -> Path:
    if env := os.environ.get(env_var):
        p = Path(env)
        if p.is_file():
            return p
    root = gradle_home() / "caches" / "modules-2" / "files-2.1" / rel_root
    if root.is_dir():
        hits = sorted(
            (p for p in root.rglob(glob_pat) if p.is_file() and "sources" not in p.name and "javadoc" not in p.name and "processor" not in p.name),
            reverse=True,
        )
        if hits:
            return hits[0]
    raise RuntimeError(f"Missing required {label} under {root}; set {env_var}")


def find_compile_deps() -> list[Path]:
    mc_jar = find_mc_jar()
    mixin_jar = find_gradle_jar("MIXIN_JAR", "net.fabricmc/sponge-mixin", "sponge-mixin-*.jar", "Sponge Mixin jar")
    jspecify_jar = find_gradle_jar("JSPECIFY_JAR", "org.jspecify/jspecify", "jspecify-*.jar", "JSpecify jar")
    dfu_jar = find_gradle_jar("DFU_JAR", "com.mojang/datafixerupper", "datafixerupper-*.jar", "DataFixerUpper jar")
    return [mc_jar, mixin_jar, jspecify_jar, dfu_jar]


def compile_classes(draconic_jar: Path) -> dict[str, bytes]:
    dep_jars = find_compile_deps()
    javac = find_java_tool("javac")

    with tempfile.TemporaryDirectory(prefix="drac_nullscape_build_") as td:
        src_root = Path(td) / "src"
        out_root = Path(td) / "out"
        out_root.mkdir()
        sources = {
            "com/brandon3055/draconicevolution/world/OalgoNullscapeChaosCompat.java": JAVA_HELPER,
            "com/brandon3055/draconicevolution/mixin/NullscapeChaosTerrainMixin.java": JAVA_MIXIN_TERRAIN,
            "com/brandon3055/draconicevolution/mixin/NullscapeChaosBiomeMixin.java": JAVA_MIXIN_BIOME,
        }
        src_paths: list[str] = []
        for rel, content in sources.items():
            fp = src_root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
            src_paths.append(str(fp))

        cp = os.pathsep.join([*(str(p) for p in dep_jars), str(draconic_jar)])
        cmd = [
            javac,
            "--release",
            "21",
            "-g",
            "-Xlint:none",
            "-cp",
            cp,
            "-d",
            str(out_root),
            *src_paths,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")

        out: dict[str, bytes] = {}
        for entry in MANAGED_ENTRIES:
            fp = out_root / entry
            if not fp.is_file():
                raise RuntimeError(f"Compiled class missing: {fp}")
            out[entry] = fp.read_bytes()
        return out


def verify_asm_and_jvm(jar_path: Path) -> None:
    asm_jars = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    dep_jars = find_compile_deps()

    with tempfile.TemporaryDirectory(prefix="drac_nullscape_verify_") as td:
        src = Path(td) / "VerifyClasses.java"
        src.write_text(VERIFY_JAVA, encoding="utf-8")
        cp = os.pathsep.join(str(p) for p in asm_jars)
        r = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"VerifyClasses compile failed:\n{r.stderr}")
        vcp = os.pathsep.join([td, *(str(p) for p in asm_jars)])
        r2 = subprocess.run([java, "-cp", vcp, "VerifyClasses", str(jar_path), *MANAGED_ENTRIES], capture_output=True, text=True)
        if r2.returncode != 0:
            raise RuntimeError(f"ASM verify failed:\n{r2.stdout}\n{r2.stderr}")

        # Real JVM -Xverify:all classload check (all 3 classes)
        jcode = """
public class LoadCheck {
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Class.forName(name, false, LoadCheck.class.getClassLoader());
        }
        System.out.println("JVM_VERIFY_OK=" + args.length);
    }
}
"""
        lsrc = Path(td) / "LoadCheck.java"
        lsrc.write_text(jcode, encoding="utf-8")
        r3 = subprocess.run([javac, "-d", td, str(lsrc)], capture_output=True, text=True)
        if r3.returncode != 0:
            raise RuntimeError(f"LoadCheck compile failed:\n{r3.stderr}")
        rcp = os.pathsep.join([td, str(jar_path), *(str(p) for p in dep_jars)])
        names = [e[:-6].replace("/", ".") for e in MANAGED_ENTRIES]
        r4 = subprocess.run([java, "-Xverify:all", "-cp", rcp, "LoadCheck", *names], capture_output=True, text=True)
        if r4.returncode != 0:
            raise RuntimeError(f"JVM verify failed:\n{r4.stdout}\n{r4.stderr}")
        print(r2.stdout.strip(), "|", r4.stdout.strip())


def analyze(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MIXINS_JSON not in names:
            raise RuntimeError(f"PRECONDITION_FAIL: missing {MIXINS_JSON}")
        cfg = json.loads(zf.read(MIXINS_JSON).decode("utf-8"))
        mixins = cfg.get("mixins")
        if not isinstance(mixins, list):
            raise RuntimeError(f"PRECONDITION_FAIL: invalid mixins array in {MIXINS_JSON}")
        if "TheEndBiomeSourceMixin" not in mixins or "EndIslandDensityFunctionMixin" not in mixins:
            raise RuntimeError("PRECONDITION_FAIL: expected upstream Draconic End mixins missing")
        has_all_entries = all(e in names for e in MANAGED_ENTRIES)
        has_any_entry = any(e in names for e in MANAGED_ENTRIES)
        has_all_names = all(m in mixins for m in NEW_MIXINS)
        has_any_name = any(m in mixins for m in NEW_MIXINS)
        if has_all_entries and has_all_names:
            return "ALREADY_PATCHED"
        if not has_any_entry and not has_any_name:
            return "UNPATCHED"
        return "PARTIAL"


def rewrite_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        entries: dict[str, tuple[bytes, int]] = {}
        with zipfile.ZipFile(jar_path, "r") as zin:
            for zi in zin.infolist():
                name = zi.filename
                if is_signature_entry(name):
                    continue
                if name in replacements:
                    entries[name] = (replacements[name], zipfile.ZIP_DEFLATED)
                else:
                    entries[name] = (zin.read(name), zi.compress_type)
        for name, data in replacements.items():
            if name not in entries:
                entries[name] = (data, zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries):
                data, ctype = entries[name]
                out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                out_zi.compress_type = ctype
                zout.writestr(out_zi, data, compress_type=ctype)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_bad_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def cmd_check(jar_path: Path) -> int:
    st = analyze(jar_path)
    print(f"CHECK {jar_path.name}: {st}")
    return 0 if st == "ALREADY_PATCHED" else 1


def cmd_apply(jar_path: Path) -> int:
    st = analyze(jar_path)
    if st == "ALREADY_PATCHED":
        print(f"APPLY {jar_path.name}: ALREADY_PATCHED")
        return 0
    compiled = compile_classes(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        cfg = json.loads(zf.read(MIXINS_JSON).decode("utf-8"))
    mixins = list(cfg["mixins"])
    for m in NEW_MIXINS:
        if m not in mixins:
            mixins.append(m)
    cfg["mixins"] = sorted(mixins)
    replacements = dict(compiled)
    replacements[MIXINS_JSON] = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
    rewrite_deterministic(jar_path, replacements)
    after = analyze(jar_path)
    if after != "ALREADY_PATCHED":
        raise RuntimeError(f"POSTCHECK_FAIL: {after}")
    verify_zip_integrity(jar_path)
    bad_jij = check_bad_jij(jar_path)
    if bad_jij != 0:
        raise RuntimeError(f"BAD_JIJ: {bad_jij}")
    verify_asm_and_jvm(jar_path)
    print(f"APPLY {jar_path.name}: PATCHED (sha256={sha256_file(jar_path)}, bad_jij={bad_jij})")
    return 0


def cmd_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="drac_nullscape_selftest_") as td:
        t1 = Path(td) / "copy1.jar"
        t2 = Path(td) / "copy2.jar"
        tneg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        shutil.copy2(jar_path, tneg)

        r0 = analyze(t1)
        cmd_apply(t1)
        h1 = sha256_file(t1)
        chk = analyze(t1)
        cmd_apply(t1)
        h1_idem = sha256_file(t1)
        idem = (h1 == h1_idem)

        cmd_apply(t2)
        h2 = sha256_file(t2)
        det = (h1 == h2)

        with zipfile.ZipFile(tneg, "r") as zf:
            bad_cfg = json.loads(zf.read(MIXINS_JSON).decode("utf-8"))
        bad_cfg["mixins"] = [m for m in bad_cfg["mixins"] if m != "TheEndBiomeSourceMixin"]
        rewrite_deterministic(tneg, {MIXINS_JSON: (json.dumps(bad_cfg, indent=2) + "\n").encode("utf-8")})
        neg_ok = False
        try:
            analyze(tneg)
        except RuntimeError as e:
            neg_ok = "PRECONDITION_FAIL" in str(e)

        verify_zip_integrity(t1)
        bad_jij = check_bad_jij(t1)
        print(f"SELF_TEST r0={r0} check={chk} IDEM={idem} DET={det} NEG={neg_ok} testzip=None bad_jij={bad_jij}")
        assert idem and det and neg_ok and bad_jij == 0
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    try:
        if args.check:
            return cmd_check(args.jar)
        if args.apply:
            return cmd_apply(args.jar)
        return cmd_self_test(args.jar)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
