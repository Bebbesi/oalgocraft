#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for The Bumblezone missing underwater fog (#3346).

Root cause:
- In Minecraft 26.4, `Camera.calculateFogType()` determines underwater fog from
  `Fluid.getFogType()` and `Fluid.getUseCameraPositionForFogDetection()` (set via
  `Fluid.Properties.fogType(FogType.WATER).useCameraPositionForFogDetection()` on
  vanilla `Fluids.WATER`), NOT from `FluidTags.WATER`.
- ResourcefulLib's `FluidProperties.Builder` defaults `fogType = FogType.NONE` and
  `useCameraPositionForFog = false`, and `NeoForgeResourcefulFluidRegistry.create()`
  forwards those defaults straight to `Fluid.Properties`.
- None of The Bumblezone's 3 fluid type builders (`SugarWaterFluidType`,
  `HoneyFluidType`, `RoyalJellyFluidType`) call `.fogType(FogType.WATER)` or
  `.useCameraPositionForFog(true)`.
- As a result, when submerged in Sugar Water (or Honey / Royal Jelly):
  1. `Camera.calculateFogType()` returns `FogType.NONE`, so `WaterFogEnvironment`
     never runs (zero underwater fog, zero biome `#bc7723` water_fog_color, zero
     underwater visibility distance clamping).
  2. Distant Horizons (`MixinVanillaFogCommon.cameraNotInFluid`) sees `FogType.NONE`
     and disables atmospheric fog (`enableVanillaFog = false` -> start/end 4.2e14..4.2e19),
     leaving the underwater scene 100% crystal-clear and overwriting Honey/Royal Jelly
     custom `modifyFogRender` fog too.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
- In `create()` of `SugarWaterFluidType`, `HoneyFluidType`, and `RoyalJellyFluidType`,
  chains `.fogType(FogType.WATER).useCameraPositionForFog(true)` immediately before
  the `ARETURN` (straight-line bytecode, zero branches, zero StackMapTable changes).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\the_bumblezone-26.4.jar")
TARGET_CLASSES = (
    "com/telepathicgrunt/the_bumblezone/fluids/SugarWaterFluidType.class",
    "com/telepathicgrunt/the_bumblezone/fluids/HoneyFluidType.class",
    "com/telepathicgrunt/the_bumblezone/fluids/RoyalJellyFluidType.class",
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchBumblezoneUnderwaterFog {
    private static final String BUILDER = "com/teamresourceful/resourcefullib/common/fluid/data/FluidProperties$Builder";
    private static final String CREATE_NAME = "create";
    private static final String CREATE_DESC = "()L" + BUILDER + ";";
    private static final String FOG_TYPE = "net/minecraft/world/level/material/FogType";
    private static final String FOG_TYPE_DESC = "(L" + FOG_TYPE + ";)L" + BUILDER + ";";
    private static final String USE_CAM_DESC = "(Z)L" + BUILDER + ";";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (CREATE_NAME.equals(mn.name) && CREATE_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + cn.name + "." + CREATE_NAME + CREATE_DESC);
            System.exit(2);
        }

        boolean hasFogType = false;
        boolean hasUseCam = false;
        AbstractInsnNode retInsn = null;
        int retCount = 0;

        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && BUILDER.equals(mi.owner)) {
                if ("fogType".equals(mi.name) && FOG_TYPE_DESC.equals(mi.desc)) {
                    hasFogType = true;
                } else if ("useCameraPositionForFog".equals(mi.name) && USE_CAM_DESC.equals(mi.desc)) {
                    hasUseCam = true;
                }
            }
            if (insn.getOpcode() == Opcodes.ARETURN) {
                retInsn = insn;
                retCount++;
            }
        }

        if (retCount != 1 || retInsn == null) {
            System.err.println("UNEXPECTED_ARETURN_COUNT " + cn.name + " count=" + retCount);
            System.exit(2);
        }

        if (hasFogType != hasUseCam) {
            System.err.println("PARTIAL_PATCH_STATE " + cn.name + " fogType=" + hasFogType + " useCam=" + hasUseCam);
            System.exit(2);
        }

        boolean alreadyPatched = hasFogType && hasUseCam;

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED " + cn.name);
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH " + cn.name);
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED " + cn.name);
                System.exit(0);
            }
            InsnList inject = new InsnList();
            inject.add(new FieldInsnNode(Opcodes.GETSTATIC, FOG_TYPE, "WATER", "L" + FOG_TYPE + ";"));
            inject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUILDER, "fogType", FOG_TYPE_DESC, false));
            inject.add(new InsnNode(Opcodes.ICONST_1));
            inject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUILDER, "useCameraPositionForFog", USE_CAM_DESC, false));
            target.instructions.insertBefore(retInsn, inject);

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED " + cn.name + " (+fogType(WATER), +useCameraPositionForFog(true))");
            System.exit(0);
        }

        System.err.println("UNKNOWN_MODE " + mode);
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchBumblezoneUnderwaterFog.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for cls in TARGET_CLASSES:
            if cls not in names:
                print(f"ERROR: missing {cls}", file=sys.stderr)
                return 2
        orig_map = {cls: z.read(cls) for cls in TARGET_CLASSES}

    needs_patch = False
    replacements: dict[str, bytes] = {}

    for idx, cls in enumerate(TARGET_CLASSES):
        in_file = td_path / f"in_{idx}.class"
        out_file = td_path / f"out_{idx}.class"
        in_file.write_bytes(orig_map[cls])

        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchBumblezoneUnderwaterFog", mode, str(in_file)]
        if mode == "apply":
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        out_txt = (r_res.stdout or r_res.stderr).strip()
        if out_txt:
            print(out_txt)

        if r_res.returncode == 2:
            return 2
        if mode == "check":
            if r_res.returncode == 1:
                needs_patch = True
            elif r_res.returncode != 0:
                return r_res.returncode
        elif mode == "apply":
            if r_res.returncode != 0:
                return r_res.returncode
            new_bytes = out_file.read_bytes()
            if new_bytes != orig_map[cls]:
                replacements[cls] = new_bytes

    if mode == "check":
        return 1 if needs_patch else 0

    if replacements:
        rewrite_jar(jar_path, replacements)
        print(f"WROTE {len(replacements)} classes -> {jar_path}")
    return 0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    c1 = td_path / "copy1.jar"
    c2 = td_path / "copy2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)

    # 1. Apply to copy1, verify check == 0, apply again (IDEM)
    rc = run_mode(c1, "apply", td_path, java, cp)
    if rc != 0:
        print(f"SELF_TEST FAIL: first apply rc={rc}", file=sys.stderr)
        return 2
    h1_after_first = sha256_file(c1)

    rc = run_mode(c1, "check", td_path, java, cp)
    if rc != 0:
        print(f"SELF_TEST FAIL: post-apply check rc={rc}", file=sys.stderr)
        return 2

    rc = run_mode(c1, "apply", td_path, java, cp)
    if rc != 0:
        print(f"SELF_TEST FAIL: second apply rc={rc}", file=sys.stderr)
        return 2
    h1_after_second = sha256_file(c1)
    if h1_after_first != h1_after_second:
        print("SELF_TEST FAIL: IDEM hash mismatch", file=sys.stderr)
        return 2

    # 2. Apply to copy2 independently (DET)
    rc = run_mode(c2, "apply", td_path, java, cp)
    if rc != 0:
        print(f"SELF_TEST FAIL: copy2 apply rc={rc}", file=sys.stderr)
        return 2
    h2 = sha256_file(c2)
    if h1_after_first != h2:
        print("SELF_TEST FAIL: DET hash mismatch", file=sys.stderr)
        return 2

    # 3. ZIP integrity + nested JiJ check
    bad_jij = 0
    with zipfile.ZipFile(c1, "r") as z:
        tz = z.testzip()
        if tz is not None:
            print(f"SELF_TEST FAIL: testzip={tz}", file=sys.stderr)
            return 2
        for info in z.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
    if bad_jij != 0:
        print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
        return 2

    # 4. NEG test: empty jar without target classes must fail closed (rc=2)
    neg_jar = td_path / "neg.jar"
    with zipfile.ZipFile(neg_jar, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    rc = run_mode(neg_jar, "check", td_path, java, cp)
    if rc != 2:
        print(f"SELF_TEST FAIL: NEG expected rc=2, got {rc}", file=sys.stderr)
        return 2

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK testzip=None BAD_JIJ=0 sha256={h1_after_first[:16]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="bz_fog_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        mode = "apply" if args.apply else "check"
        return run_mode(args.jar, mode, td_path, java, cp)


if __name__ == "__main__":
    sys.exit(main())
