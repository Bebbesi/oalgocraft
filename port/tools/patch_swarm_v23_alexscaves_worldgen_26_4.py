#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Alex's Caves Overworld worldgen (#3626/#3654).

Fixes 3 P0 Overworld worldgen bugs in C:\\oalgocraft\\_build\\merged-suites-v4\\AlexsCaves-Suite-26.4.jar:
1. All 6 Alex's Caves biomes dead on Overworld under Blueprint ModdedBiomeSource:
   - ChunkStatusMixin.ac_setWorldSeed checks `generator.getBiomeSource() instanceof MultiNoiseBiomeSource`
     (false when Blueprint wraps Overworld in ModdedBiomeSource), leaving inner lastSampledSeed=0L
     and lastSampledDimension=null.
   - CommonEvents.onServerAboutToStart sets resourceKeyMap only on the outer ModdedBiomeSource,
     leaving inner MultiNoiseBiomeSource.map empty {} so ac_resolveCaveBiome returns null 100% of the time.
   Fix: Emit OalgoBiomeSourceUnwrap helper class (reflectively invokes ModdedBiomeSource.getOriginalSource())
   and wire it into ChunkStatusMixin.ac_setWorldSeed + CommonEvents.onServerAboutToStart.
2. Swapped temperature & humidity in BiomeGenerationNoiseCondition.test():
   - TargetPoint.temperature() was stored in local 12 (checked against this.humidity), and
     TargetPoint.humidity() was stored in local 13 (checked against this.temperature).
   Fix: Swap FSTORE 12 <-> FSTORE 13 immediately after temperature()/humidity() unquantizeCoord().
3. Structure-set salt overflow & collisions:
   - data/alexscaves/worldgen/structure_set/donut_arch.json: salt 22331293834 (> INT32_MAX) -> 1833129383.
   - data/alexscaves/worldgen/structure_set/acid_pit.json: salt 2 (collides with ocean_trench) -> 102.
   - data/alexscaves/worldgen/structure_set/cake_cave.json: salt 3 (collides with ferrocave) -> 103.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsCaves-Suite-26.4.jar")
HELPER_ENTRY = "com/github/alexmodguy/alexscaves/server/level/biome/OalgoBiomeSourceUnwrap.class"
CHUNK_STATUS_ENTRY = "com/github/alexmodguy/alexscaves/mixin/ChunkStatusMixin.class"
COMMON_EVENTS_ENTRY = "com/github/alexmodguy/alexscaves/server/event/CommonEvents.class"
NOISE_COND_ENTRY = "com/github/alexmodguy/alexscaves/server/config/BiomeGenerationNoiseCondition.class"
SALT_FIXES = {
    "data/alexscaves/worldgen/structure_set/donut_arch.json": (22331293834, 1833129383),
    "data/alexscaves/worldgen/structure_set/acid_pit.json": (2, 102),
    "data/alexscaves/worldgen/structure_set/cake_cave.json": (3, 103),
}
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER_SRC = r"""
package com.github.alexmodguy.alexscaves.server.level.biome;

import java.lang.reflect.Method;
import java.util.Map;
import net.minecraft.world.level.biome.BiomeSource;

public final class OalgoBiomeSourceUnwrap {
    private static volatile Method cachedGetOriginal;
    private static volatile boolean lookupDone;

    private OalgoBiomeSourceUnwrap() {
    }

    public static BiomeSource unwrap(BiomeSource source) {
        BiomeSource cur = source;
        for (int i = 0; i < 8 && cur != null; i++) {
            String clsName = cur.getClass().getName();
            if (!"com.teamabnormals.blueprint.common.world.modification.ModdedBiomeSource".equals(clsName)) {
                break;
            }
            try {
                Method m = cachedGetOriginal;
                if (m == null && !lookupDone) {
                    m = cur.getClass().getMethod("getOriginalSource");
                    cachedGetOriginal = m;
                    lookupDone = true;
                }
                if (m == null) {
                    break;
                }
                Object next = m.invoke(cur);
                if (next instanceof BiomeSource bs && bs != cur) {
                    cur = bs;
                } else {
                    break;
                }
            } catch (Throwable ignored) {
                break;
            }
        }
        return cur;
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    public static void setResourceKeyMapUnwrapped(BiomeSourceAccessor accessor, Map map) {
        if (accessor == null) {
            return;
        }
        accessor.setResourceKeyMap(map);
        if (accessor instanceof BiomeSource bs) {
            BiomeSource inner = unwrap(bs);
            if (inner != bs && inner instanceof BiomeSourceAccessor innerAcc) {
                innerAcc.setResourceKeyMap(map);
            }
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

public class PatchAlexsCavesWorldgen {
    private static final String HELPER = "com/github/alexmodguy/alexscaves/server/level/biome/OalgoBiomeSourceUnwrap";
    private static final String BIOME_SOURCE = "net/minecraft/world/level/biome/BiomeSource";
    private static final String BIOME_SOURCE_ACC = "com/github/alexmodguy/alexscaves/server/level/biome/BiomeSourceAccessor";
    private static final String CHUNK_GEN = "net/minecraft/world/level/chunk/ChunkGenerator";
    private static final String TARGET_POINT = "net/minecraft/world/level/biome/Climate$TargetPoint";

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

    private static boolean patchChunkStatus(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean foundTarget = false;
        boolean already = false;
        for (MethodNode mn : cn.methods) {
            if (!"ac_setWorldSeed".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && CHUNK_GEN.equals(mi.owner)
                        && "getBiomeSource".equals(mi.name)
                        && ("()L" + BIOME_SOURCE + ";").equals(mi.desc)) {
                    foundTarget = true;
                    AbstractInsnNode next = mi.getNext();
                    if (next instanceof MethodInsnNode nmi
                            && nmi.getOpcode() == Opcodes.INVOKESTATIC
                            && HELPER.equals(nmi.owner)
                            && "unwrap".equals(nmi.name)) {
                        already = true;
                    } else if (apply) {
                        mn.instructions.insert(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, HELPER, "unwrap",
                                "(L" + BIOME_SOURCE + ";)L" + BIOME_SOURCE + ";", false));
                    }
                    break;
                }
            }
        }
        if (!foundTarget) throw new IllegalStateException("ChunkStatusMixin.ac_setWorldSeed getBiomeSource not found");
        if (apply && !already) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, "ChunkStatusMixin");
            Files.write(outFile, out);
        }
        return already;
    }

    private static boolean patchCommonEvents(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean found = false;
        boolean already = false;
        for (MethodNode mn : cn.methods) {
            if (!"onServerAboutToStart".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && BIOME_SOURCE_ACC.equals(mi.owner)
                            && "setResourceKeyMap".equals(mi.name)
                            && "(Ljava/util/Map;)V".equals(mi.desc)) {
                        found = true;
                        if (apply) {
                            mi.setOpcode(Opcodes.INVOKESTATIC);
                            mi.owner = HELPER;
                            mi.name = "setResourceKeyMapUnwrapped";
                            mi.desc = "(L" + BIOME_SOURCE_ACC + ";Ljava/util/Map;)V";
                            mi.itf = false;
                        }
                        break;
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && HELPER.equals(mi.owner)
                            && "setResourceKeyMapUnwrapped".equals(mi.name)) {
                        found = true;
                        already = true;
                        break;
                    }
                }
            }
        }
        if (!found) throw new IllegalStateException("CommonEvents.onServerAboutToStart setResourceKeyMap not found");
        if (apply && !already) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, "CommonEvents");
            Files.write(outFile, out);
        }
        return already;
    }

    private static boolean patchNoiseCondition(Path inFile, Path outFile, boolean apply) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        VarInsnNode tempStore = null;
        VarInsnNode humStore = null;
        for (MethodNode mn : cn.methods) {
            if (!"test".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && TARGET_POINT.equals(mi.owner)
                        && "()J".equals(mi.desc)) {
                    if ("temperature".equals(mi.name)) {
                        AbstractInsnNode n1 = mi.getNext();
                        AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                        if (n2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FSTORE) {
                            tempStore = vi;
                        }
                    } else if ("humidity".equals(mi.name)) {
                        AbstractInsnNode n1 = mi.getNext();
                        AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                        if (n2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FSTORE) {
                            humStore = vi;
                        }
                    }
                }
            }
        }
        if (tempStore == null || humStore == null) {
            throw new IllegalStateException("BiomeGenerationNoiseCondition.test temperature/humidity FSTORE not found");
        }
        // In buggy bytecode: temperature -> FSTORE 12, humidity -> FSTORE 13 (but humidity[] checks FLOAD 12, temperature[] checks FLOAD 13)
        // Fixed bytecode: temperature -> FSTORE 13, humidity -> FSTORE 12
        boolean already = (tempStore.var == 13 && humStore.var == 12);
        if (!already && !(tempStore.var == 12 && humStore.var == 13)) {
            throw new IllegalStateException("Unexpected temp/hum FSTORE vars: " + tempStore.var + "/" + humStore.var);
        }
        if (apply && !already) {
            tempStore.var = 13;
            humStore.var = 12;
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, "BiomeGenerationNoiseCondition");
            Files.write(outFile, out);
        }
        return already;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        Path dir = Paths.get(args[1]);
        boolean c1 = patchChunkStatus(dir.resolve("ChunkStatusMixin.class"), dir.resolve("ChunkStatusMixin.out.class"), apply);
        boolean c2 = patchCommonEvents(dir.resolve("CommonEvents.class"), dir.resolve("CommonEvents.out.class"), apply);
        boolean c3 = patchNoiseCondition(dir.resolve("BiomeGenerationNoiseCondition.class"), dir.resolve("BiomeGenerationNoiseCondition.out.class"), apply);
        if (!apply) {
            if (c1 && c2 && c3) {
                System.out.println("CLASSES_ALREADY_PATCHED");
                System.exit(0);
            }
            System.out.println("CLASSES_NEED_PATCH c1=" + c1 + " c2=" + c2 + " c3=" + c3);
            System.exit(1);
        }
        System.out.println("CLASSES_PATCHED already=(" + c1 + "," + c2 + "," + c3 + ")");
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


def compile_helper_class(td: Path, javac: str, jar_path: Path) -> bytes:
    """Compile OalgoBiomeSourceUnwrap against minimal MC stubs + BiomeSourceAccessor from JAR."""
    stub_dir = td / "stubs"
    stubs = {
        "net/minecraft/world/level/biome/BiomeSource.java": "package net.minecraft.world.level.biome;\npublic abstract class BiomeSource {}\n",
        "net/minecraft/world/level/biome/Biome.java": "package net.minecraft.world.level.biome;\npublic final class Biome {}\n",
        "net/minecraft/resources/ResourceKey.java": "package net.minecraft.resources;\npublic class ResourceKey<T> {}\n",
        "net/minecraft/core/Holder.java": "package net.minecraft.core;\npublic interface Holder<T> {}\n",
    }
    stub_files = []
    for rel, code in stubs.items():
        p = stub_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code, encoding="utf-8")
        stub_files.append(str(p))
    helper_dir = td / "helper_src" / "com" / "github" / "alexmodguy" / "alexscaves" / "server" / "level" / "biome"
    helper_dir.mkdir(parents=True, exist_ok=True)
    helper_java = helper_dir / "OalgoBiomeSourceUnwrap.java"
    helper_java.write_text(JAVA_HELPER_SRC, encoding="utf-8")
    out_dir = td / "helper_out"
    out_dir.mkdir(exist_ok=True)
    cmd = [
        javac, "--release", "21",
        "-cp", str(jar_path),
        "-d", str(out_dir),
        *stub_files,
        str(helper_java),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac helper failed:\n{res.stderr}")
    return (out_dir / HELPER_ENTRY).read_bytes()


def run_patch(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = os.pathsep.join(find_asm_paths())

    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for req in (CHUNK_STATUS_ENTRY, COMMON_EVENTS_ENTRY, NOISE_COND_ENTRY, *SALT_FIXES.keys()):
            if req not in names:
                print(f"ERROR: missing {req} in {jar_path}", file=sys.stderr)
                return 2
        c1 = z.read(CHUNK_STATUS_ENTRY)
        c2 = z.read(COMMON_EVENTS_ENTRY)
        c3 = z.read(NOISE_COND_ENTRY)
        existing_helper = z.read(HELPER_ENTRY) if HELPER_ENTRY in names else None
        salt_jsons = {k: z.read(k) for k in SALT_FIXES}

    with tempfile.TemporaryDirectory(prefix="ac_wg_") as td_str:
        td = Path(td_str)
        expected_helper = compile_helper_class(td, javac, jar_path)
        helper_ok = existing_helper == expected_helper

        (td / "ChunkStatusMixin.class").write_bytes(c1)
        (td / "CommonEvents.class").write_bytes(c2)
        (td / "BiomeGenerationNoiseCondition.class").write_bytes(c3)

        patcher_java = td / "PatchAlexsCavesWorldgen.java"
        patcher_java.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", asm_cp, "-d", str(td), str(patcher_java)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td}{os.pathsep}{asm_cp}", "PatchAlexsCavesWorldgen", mode, str(td)],
            capture_output=True, text=True,
        )
        cls_out = (r_res.stdout or r_res.stderr).strip()

        salt_replacements: dict[str, bytes] = {}
        salts_ok = True
        for path, (old_salt, new_salt) in SALT_FIXES.items():
            data = json.loads(salt_jsons[path].decode("utf-8-sig"))
            cur_salt = data.get("placement", {}).get("salt")
            if cur_salt == new_salt:
                continue
            if cur_salt != old_salt:
                print(f"ERROR: unexpected salt in {path}: {cur_salt}", file=sys.stderr)
                return 2
            salts_ok = False
            if apply:
                data["placement"]["salt"] = new_salt
                salt_replacements[path] = (json.dumps(data, indent=2) + "\n").encode("utf-8")

        if not apply:
            if r_res.returncode == 0 and helper_ok and salts_ok:
                print(f"ALREADY_PATCHED AlexsCaves worldgen ({cls_out}, helperOk=True, saltsOk=True)")
                return 0
            print(f"NEEDS_PATCH AlexsCaves worldgen ({cls_out}, helperOk={helper_ok}, saltsOk={salts_ok})")
            return 1

        if r_res.returncode != 0:
            print(cls_out, file=sys.stderr)
            return 2

        replacements: dict[str, bytes] = {}
        if not helper_ok:
            replacements[HELPER_ENTRY] = expected_helper
        for src_name, entry in (
            ("ChunkStatusMixin.out.class", CHUNK_STATUS_ENTRY),
            ("CommonEvents.out.class", COMMON_EVENTS_ENTRY),
            ("BiomeGenerationNoiseCondition.out.class", NOISE_COND_ENTRY),
        ):
            out_p = td / src_name
            if out_p.is_file():
                replacements[entry] = out_p.read_bytes()
        replacements.update(salt_replacements)

        if not replacements:
            print(f"NOOP_ALREADY_PATCHED AlexsCaves worldgen")
            return 0

        rewrite_jar(jar_path, replacements)
        print(f"PATCHED AlexsCaves worldgen ({len(replacements)} entries -> {jar_path})")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ac_wg_selftest_") as td_str:
        td = Path(td_str)
        copy1 = td / "ac1.jar"
        copy2 = td / "ac2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        assert run_patch(copy1, apply=True) == 0
        h1 = sha256_file(copy1)
        assert run_patch(copy1, apply=False) == 0
        # Idempotency
        assert run_patch(copy1, apply=True) == 0
        h1_again = sha256_file(copy1)
        idem = (h1 == h1_again)
        # Determinism
        assert run_patch(copy2, apply=True) == 0
        det = (h1 == sha256_file(copy2))
        # Negative test: corrupt jar without target class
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
