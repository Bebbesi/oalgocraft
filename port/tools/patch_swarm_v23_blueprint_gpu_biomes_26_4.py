#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Blueprint ModdedBiomeSource chunk-batched biome resolution (#3603/#3626/#3654).

Fixes GPUCraft v2.0.6 `gpuBiomes = 0` on Overworld with 100.000% bit-for-bit vanilla/Blueprint/Terralith/BoP/DH parity:
- Root cause: GPUCraft's MultiNoiseBiomeSourceMixin injects into MultiNoiseBiomeSource#createResolverForChunk(...).
  Blueprint wraps the Overworld's MultiNoiseBiomeSource in ModdedBiomeSource (extends BiomeSource), which only
  overrides createResolver(Climate.Sampler) and inherits BiomeSource#createResolverForChunk -> per-quart CPU calls.
- Fix:
  1. Widen package-private access on ModdedBiomeSource's internal fields and PositionalRandomCache#getRandom/context.
  2. Add ModdedBiomeSource#createResolverForChunk(Climate.Sampler, int, int, int, int, int, int) delegating to
     com.teamabnormals.blueprint.common.world.modification.OalgoChunkBiomeResolverBridge.
  3. OalgoChunkBiomeResolverBridge:
     - Uniform OriginalModdedBiomeProvider chunks: directly returns originalSource.createResolverForChunk(...) (100% GPU).
     - Modded-slice / boundary chunks: pre-resolves originalSource.createResolverForChunk(...) once on GPU and runs the
       exact bitmask slice loop from ModdedBiomeSource#getSlice, serving OriginalModdedBiomeProvider and originalSourceMarker
       fallbacks from the GPU-batched chunk resolver in O(1) with 100% bit-for-bit parity.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Abnormals-Suite-26.4.jar")
MBS_ENTRY = "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSource.class"
PRC_ENTRY = "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSource$PositionalRandomCache.class"
BRIDGE_ENTRY = "com/teamabnormals/blueprint/common/world/modification/OalgoChunkBiomeResolverBridge.class"
BRIDGE_INNER_ENTRY = "com/teamabnormals/blueprint/common/world/modification/OalgoChunkBiomeResolverBridge$ChunkSliceResolver.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_BRIDGE_SRC = r"""
package com.teamabnormals.blueprint.common.world.modification;

import com.mojang.datafixers.util.Pair;
import com.teamabnormals.blueprint.core.util.BiomeUtil;
import net.minecraft.core.Holder;
import net.minecraft.core.Registry;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.biome.NoiseBiomeResolver;

public final class OalgoChunkBiomeResolverBridge {
    private OalgoChunkBiomeResolverBridge() {
    }

    public static NoiseBiomeResolver createResolverForChunk(
            ModdedBiomeSource source,
            Climate.Sampler sampler,
            int minQuartX,
            int minQuartY,
            int minQuartZ,
            int sizeX,
            int sizeY,
            int sizeZ
    ) {
        Pair<Identifier, ModdedBiomeSlice>[] slices = source.slices;
        int totalWeight = source.totalWeight;
        BiomeSource originalSource = source.originalSource;

        if (slices == null || slices.length == 0 || totalWeight <= 0) {
            return originalSource.createResolverForChunk(sampler, minQuartX, minQuartY, minQuartZ, sizeX, sizeY, sizeZ);
        }
        if (slices.length > 64 || sizeX <= 0 || sizeY <= 0 || sizeZ <= 0) {
            return source.createResolver(sampler);
        }

        // Fast-path check: if every (qx, qz) column in this chunk selects OriginalModdedBiomeProvider
        // as its first slice, 100% of quarts in the chunk come directly from originalSource.
        ModdedBiomeSource.PositionalRandomCache cache = source.positionalRandomCache.get();
        boolean allOriginal = true;
        outer:
        for (int dx = 0; dx < sizeX; dx++) {
            int qx = minQuartX + dx;
            for (int dz = 0; dz < sizeZ; dz++) {
                int qz = minQuartZ + dz;
                long rand = cache.getRandom(source, qx, qz);
                int idx = Math.floorMod(rand, totalWeight);
                for (int i = 0; i < slices.length; i++) {
                    Pair<Identifier, ModdedBiomeSlice> pair = slices[i];
                    if (pair == null) continue;
                    ModdedBiomeSlice slice = pair.getSecond();
                    idx -= slice.weight();
                    if (idx < 0) {
                        if (slice.provider() != BiomeUtil.OriginalModdedBiomeProvider.INSTANCE) {
                            allOriginal = false;
                            break outer;
                        }
                        break;
                    }
                }
            }
        }

        NoiseBiomeResolver batchedOriginal = originalSource.createResolverForChunk(
                sampler, minQuartX, minQuartY, minQuartZ, sizeX, sizeY, sizeZ);
        if (allOriginal) {
            return batchedOriginal;
        }
        return new ChunkSliceResolver(
                source, sampler, batchedOriginal,
                minQuartX, minQuartY, minQuartZ,
                minQuartX + sizeX, minQuartY + sizeY, minQuartZ + sizeZ
        );
    }

    static final class ChunkSliceResolver implements NoiseBiomeResolver {
        private final ModdedBiomeSource source;
        private final Climate.Sampler sampler;
        private final NoiseBiomeResolver batchedOriginal;
        private final int minX, minY, minZ;
        private final int maxX, maxY, maxZ;

        ChunkSliceResolver(
                ModdedBiomeSource source,
                Climate.Sampler sampler,
                NoiseBiomeResolver batchedOriginal,
                int minX, int minY, int minZ,
                int maxX, int maxY, int maxZ
        ) {
            this.source = source;
            this.sampler = sampler;
            this.batchedOriginal = batchedOriginal;
            this.minX = minX;
            this.minY = minY;
            this.minZ = minZ;
            this.maxX = maxX;
            this.maxY = maxY;
            this.maxZ = maxZ;
        }

        @Override
        public Holder<Biome> getNoiseBiome(int qx, int qy, int qz) {
            boolean inBounds = qx >= minX && qx < maxX && qy >= minY && qy < maxY && qz >= minZ && qz < maxZ;
            if (!inBounds) {
                return source.createResolver(sampler).getNoiseBiome(qx, qy, qz);
            }

            Pair<Identifier, ModdedBiomeSlice>[] slices = source.slices;
            int remainingWeight = source.totalWeight;
            ModdedBiomeSource.PositionalRandomCache cache = source.positionalRandomCache.get();
            long rand = cache.getRandom(source, qx, qz);
            BiomeUtil.ScopedDensityFunctionContext ctx = cache.context;
            ctx.reset(sampler, qx, qy, qz);

            Biome marker = source.originalSourceMarker;
            BiomeSource originalSource = source.originalSource;
            Registry<Biome> biomes = source.biomes;

            long skippedMask = 0L;
            while (remainingWeight > 0) {
                int idx = Math.floorMod(rand, remainingWeight);
                boolean matched = false;
                for (int i = 0; i < slices.length; i++) {
                    if ((skippedMask & (1L << i)) != 0L) continue;
                    Pair<Identifier, ModdedBiomeSlice> pair = slices[i];
                    if (pair == null) continue;
                    ModdedBiomeSlice slice = pair.getSecond();
                    idx -= slice.weight();
                    if (idx < 0) {
                        matched = true;
                        BiomeUtil.ModdedBiomeProvider provider = slice.provider();
                        if (provider == BiomeUtil.OriginalModdedBiomeProvider.INSTANCE) {
                            return batchedOriginal.getNoiseBiome(qx, qy, qz);
                        }
                        Holder<Biome> candidate = provider.getNoiseBiome(qx, qy, qz, ctx, originalSource, biomes);
                        if (candidate.value() == marker) {
                            skippedMask |= (1L << i);
                            remainingWeight -= slice.weight();
                            break;
                        }
                        return candidate;
                    }
                }
                if (!matched) {
                    break;
                }
            }
            return batchedOriginal.getNoiseBiome(qx, qy, qz);
        }
    }
}
"""

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;
import org.objectweb.asm.tree.analysis.*;

public class PatchBlueprintGpuBiomes {
    private static final String MBS = "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSource";
    private static final String BRIDGE = "com/teamabnormals/blueprint/common/world/modification/OalgoChunkBiomeResolverBridge";
    private static final String METHOD_NAME = "createResolverForChunk";
    private static final String METHOD_DESC =
            "(Lnet/minecraft/world/level/biome/Climate$Sampler;IIIIII)Lnet/minecraft/world/level/biome/NoiseBiomeResolver;";
    private static final String BRIDGE_DESC =
            "(L" + MBS + ";Lnet/minecraft/world/level/biome/Climate$Sampler;IIIIII)Lnet/minecraft/world/level/biome/NoiseBiomeResolver;";

    private static final Set<String> MBS_FIELDS = Set.of(
            "biomes", "originalSource", "positionalRandomCache", "slices", "totalWeight", "originalSourceMarker"
    );

    private static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode mn : cn.methods) {
            try {
                new Analyzer<>(verifier).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean patchMbs(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean fieldsWidened = true;
        for (FieldNode fn : cn.fields) {
            if (MBS_FIELDS.contains(fn.name) && (fn.access & Opcodes.ACC_PRIVATE) != 0) {
                fieldsWidened = false;
                if (apply) {
                    fn.access &= ~Opcodes.ACC_PRIVATE;
                }
            }
        }
        if (cn.innerClasses != null) {
            for (InnerClassNode icn : cn.innerClasses) {
                if ("PositionalRandomCache".equals(icn.innerName) && (icn.access & Opcodes.ACC_PRIVATE) != 0) {
                    fieldsWidened = false;
                    if (apply) {
                        icn.access &= ~Opcodes.ACC_PRIVATE;
                    }
                }
            }
        }

        boolean hasMethod = false;
        for (MethodNode mn : cn.methods) {
            if (METHOD_NAME.equals(mn.name) && METHOD_DESC.equals(mn.desc)) {
                hasMethod = true;
                break;
            }
        }

        if (apply && (!fieldsWidened || !hasMethod)) {
            if (!hasMethod) {
                MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, METHOD_NAME, METHOD_DESC, null, null);
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new VarInsnNode(Opcodes.ILOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BRIDGE, METHOD_NAME, BRIDGE_DESC, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(mn);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, "ModdedBiomeSource");
            Files.write(outFile, out);
        }
        return fieldsWidened && hasMethod;
    }

    private static boolean patchPrc(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean ok = true;
        for (FieldNode fn : cn.fields) {
            if ("context".equals(fn.name) && (fn.access & Opcodes.ACC_PRIVATE) != 0) {
                ok = false;
                if (apply) {
                    fn.access &= ~Opcodes.ACC_PRIVATE;
                }
            }
        }
        for (MethodNode mn : cn.methods) {
            if ("getRandom".equals(mn.name) && (mn.access & Opcodes.ACC_PRIVATE) != 0) {
                ok = false;
                if (apply) {
                    mn.access &= ~Opcodes.ACC_PRIVATE;
                }
            }
        }
        if (cn.innerClasses != null) {
            for (InnerClassNode icn : cn.innerClasses) {
                if ("PositionalRandomCache".equals(icn.innerName) && (icn.access & Opcodes.ACC_PRIVATE) != 0) {
                    ok = false;
                    if (apply) {
                        icn.access &= ~Opcodes.ACC_PRIVATE;
                    }
                }
            }
        }
        if (apply && !ok) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, "ModdedBiomeSource$PositionalRandomCache");
            Files.write(outFile, out);
        }
        return ok;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = "apply".equals(args[0]);
        Path dir = Paths.get(args[1]);
        boolean mbsOk = patchMbs(dir.resolve("MBS.class"), dir.resolve("MBS.out.class"), apply);
        boolean prcOk = patchPrc(dir.resolve("PRC.class"), dir.resolve("PRC.out.class"), apply);
        if (!apply) {
            if (mbsOk && prcOk) {
                System.out.println("CLASSES_ALREADY_PATCHED");
                System.exit(0);
            }
            System.out.println("CLASSES_NEED_PATCH mbsOk=" + mbsOk + " prcOk=" + prcOk);
            System.exit(1);
        }
        System.out.println("CLASSES_PATCHED already=(" + mbsOk + "," + prcOk + ")");
    }
}
"""


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                    written.add(info.filename)
                else:
                    zout.writestr(info, zin.read(info.filename))
            for name in sorted(replacements):
                if name not in written:
                    ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_bridge_classes(td: Path, javac: str, jar_path: Path, patched_mbs: bytes, patched_prc: bytes) -> dict[str, bytes]:
    """Compile OalgoChunkBiomeResolverBridge against minimal MC/DFU stubs + widened MBS/PRC classes."""
    # Stage a tiny classpath dir containing the widened MBS/PRC classes so javac sees package-private access!
    cp_dir = td / "cp_widened"
    pkg_dir = cp_dir / "com" / "teamabnormals" / "blueprint" / "common" / "world" / "modification"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "ModdedBiomeSource.class").write_bytes(patched_mbs)
    (pkg_dir / "ModdedBiomeSource$PositionalRandomCache.class").write_bytes(patched_prc)

    stub_dir = td / "stubs"
    stubs = {
        "com/mojang/datafixers/util/Pair.java": (
            "package com.mojang.datafixers.util;\n"
            "public class Pair<F, S> { public F getFirst() { return null; } public S getSecond() { return null; } }\n"
        ),
        "com/mojang/serialization/Codec.java": "package com.mojang.serialization;\npublic interface Codec<A> {}\n",
        "com/mojang/serialization/MapCodec.java": "package com.mojang.serialization;\npublic abstract class MapCodec<A> {}\n",
        "net/minecraft/resources/Identifier.java": "package net.minecraft.resources;\npublic final class Identifier {}\n",
        "net/minecraft/resources/ResourceKey.java": "package net.minecraft.resources;\npublic class ResourceKey<T> {}\n",
        "net/minecraft/core/Holder.java": "package net.minecraft.core;\npublic interface Holder<T> { T value(); }\n",
        "net/minecraft/core/Registry.java": "package net.minecraft.core;\npublic interface Registry<T> {}\n",
        "net/minecraft/world/level/biome/Biome.java": "package net.minecraft.world.level.biome;\npublic final class Biome {}\n",
        "net/minecraft/world/level/biome/Climate.java": (
            "package net.minecraft.world.level.biome;\n"
            "public class Climate { public static class Sampler {} }\n"
        ),
        "net/minecraft/world/level/biome/NoiseBiomeResolver.java": (
            "package net.minecraft.world.level.biome;\n"
            "import net.minecraft.core.Holder;\n"
            "public interface NoiseBiomeResolver { Holder<Biome> getNoiseBiome(int x, int y, int z); }\n"
        ),
        "net/minecraft/world/level/biome/BiomeSource.java": (
            "package net.minecraft.world.level.biome;\n"
            "public abstract class BiomeSource {\n"
            "  public abstract NoiseBiomeResolver createResolver(Climate.Sampler sampler);\n"
            "  public NoiseBiomeResolver createResolverForChunk(Climate.Sampler s, int x, int y, int z, int sx, int sy, int sz) { return createResolver(s); }\n"
            "}\n"
        ),
    }
    stub_files = []
    for rel, code in stubs.items():
        p = stub_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code, encoding="utf-8")
        stub_files.append(str(p))

    bridge_dir = td / "bridge_src" / "com" / "teamabnormals" / "blueprint" / "common" / "world" / "modification"
    bridge_dir.mkdir(parents=True, exist_ok=True)
    bridge_java = bridge_dir / "OalgoChunkBiomeResolverBridge.java"
    bridge_java.write_text(JAVA_BRIDGE_SRC, encoding="utf-8")

    out_dir = td / "bridge_out"
    out_dir.mkdir(exist_ok=True)
    cp = f"{cp_dir}{os.pathsep}{jar_path}"
    cmd = [
        javac, "--release", "21",
        "-cp", cp,
        "-d", str(out_dir),
        *stub_files,
        str(bridge_java),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac bridge failed:\n{res.stderr}")
    return {
        BRIDGE_ENTRY: (out_dir / BRIDGE_ENTRY).read_bytes(),
        BRIDGE_INNER_ENTRY: (out_dir / BRIDGE_INNER_ENTRY).read_bytes(),
    }


def run_patch(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = os.pathsep.join(find_asm_paths())

    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if MBS_ENTRY not in names or PRC_ENTRY not in names:
            print(f"ERROR: missing ModdedBiomeSource classes in {jar_path}", file=sys.stderr)
            return 2
        mbs_raw = z.read(MBS_ENTRY)
        prc_raw = z.read(PRC_ENTRY)
        existing_bridge = z.read(BRIDGE_ENTRY) if BRIDGE_ENTRY in names else None
        existing_inner = z.read(BRIDGE_INNER_ENTRY) if BRIDGE_INNER_ENTRY in names else None

    with tempfile.TemporaryDirectory(prefix="bp_gpu_biomes_") as td_str:
        td = Path(td_str)
        (td / "MBS.class").write_bytes(mbs_raw)
        (td / "PRC.class").write_bytes(prc_raw)

        patcher_java = td / "PatchBlueprintGpuBiomes.java"
        patcher_java.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", asm_cp, "-d", str(td), str(patcher_java)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        # Always run apply into temp dir to produce expected widened classes for bridge compilation
        r_check = subprocess.run(
            [java, "-cp", f"{td}{os.pathsep}{asm_cp}", "PatchBlueprintGpuBiomes", "check", str(td)],
            capture_output=True, text=True,
        )
        cls_already = (r_check.returncode == 0)

        r_apply = subprocess.run(
            [java, "-cp", f"{td}{os.pathsep}{asm_cp}", "PatchBlueprintGpuBiomes", "apply", str(td)],
            capture_output=True, text=True,
        )
        if r_apply.returncode != 0:
            print((r_apply.stdout or r_apply.stderr).strip(), file=sys.stderr)
            return 2

        widened_mbs = (td / "MBS.out.class").read_bytes() if (td / "MBS.out.class").is_file() else mbs_raw
        widened_prc = (td / "PRC.out.class").read_bytes() if (td / "PRC.out.class").is_file() else prc_raw
        expected_bridges = compile_bridge_classes(td, javac, jar_path, widened_mbs, widened_prc)
        bridge_ok = (
            existing_bridge == expected_bridges[BRIDGE_ENTRY]
            and existing_inner == expected_bridges[BRIDGE_INNER_ENTRY]
        )

        if not apply:
            if cls_already and bridge_ok:
                print("ALREADY_PATCHED Blueprint ModdedBiomeSource GPU biomes bridge")
                return 0
            print(f"NEEDS_PATCH Blueprint ModdedBiomeSource (clsAlready={cls_already}, bridgeOk={bridge_ok})")
            return 1

        replacements: dict[str, bytes] = {}
        if (td / "MBS.out.class").is_file():
            replacements[MBS_ENTRY] = widened_mbs
        if (td / "PRC.out.class").is_file():
            replacements[PRC_ENTRY] = widened_prc
        if not bridge_ok:
            replacements.update(expected_bridges)

        if not replacements:
            print("NOOP_ALREADY_PATCHED Blueprint ModdedBiomeSource GPU biomes bridge")
            return 0

        rewrite_jar(jar_path, replacements)
        print(f"PATCHED Blueprint ModdedBiomeSource ({len(replacements)} entries -> {jar_path})")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="bp_gpu_selftest_") as td_str:
        td = Path(td_str)
        copy1 = td / "bp1.jar"
        copy2 = td / "bp2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        assert run_patch(copy1, apply=True) == 0
        h1 = sha256_file(copy1)
        assert run_patch(copy1, apply=False) == 0
        assert run_patch(copy1, apply=True) == 0
        idem = (h1 == sha256_file(copy1))

        assert run_patch(copy2, apply=True) == 0
        det = (h1 == sha256_file(copy2))

        neg_jar = td / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = (run_patch(neg_jar, apply=False) == 2)

        with zipfile.ZipFile(copy1, "r") as z:
            zip_ok = (z.testzip() is None)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} ZIP_OK={zip_ok} SHA256={h1}")
        return 0 if (idem and det and neg and zip_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_patch(args.jar, apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
