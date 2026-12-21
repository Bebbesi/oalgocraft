#!/usr/bin/env python3
"""p3f fix for Sophisticated-Suite-26.4.jar (sophisticatedcore:xp_still null LiquidBlock supplier).

Root cause (client latest.log 2026-12-20 15:37, "Rendering screen" crash):
  NeoForge 26.4 replaced BaseFlowingFluid.Properties#block(...) with the constructor
  `BaseFlowingFluid(Fluid.Properties, Supplier<LiquidBlock> block)`; `createLegacyBlock`
  does `if (block != null) block.get().defaultBlockState()...` else AIR.
  The sophisticatedcore port registers its experience fluid as
      new BaseFlowingFluid(props, () -> null)          // ModFluids.lambda$static$0 / $1
  so the supplier is non-null but returns null -> every
  `fluid.defaultFluidState().createLegacyBlock()` NPEs:
      "Cannot invoke LiquidBlock.defaultBlockState() because the return value of Supplier.get() is null"
  Hit by every client path that enumerates all source fluids and renders them:
    - Undergarden CloggrumBucketModel (creative tab / JEI cloggrum bucket for every fluid)
    - Tinkers' Construct TankItem/CopperCanItem.addFilledVariants (creative tab + JEI) ->
      TankModel.bakeWithFluid -> Mantle MantleFluidProperties.getLightLevel(Fluid) -> createLegacyBlock
    - Mantle FluidRenderer, AE2/Create/Jade fluid renderers, bucket placement (server NPE)
  Upstream sophisticatedcore never sets a block for this fluid (block == null -> AIR).

Fix (idempotent, 1 class, OW2 ASM 9.x):
  In ModFluids, replace the `invokedynamic Supplier.get -> ()->null` that is passed as the block
  supplier with `aconst_null`, restoring upstream semantics (createLegacyBlock returns AIR).
  Same stack effect, no branches touched, frames unchanged.

Usage:
  python -B patch_swarm_p3f_sophisticated_xp_fluid_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3f_sophisticated_xp_fluid_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "Sophisticated-Suite-26.4.jar"
TARGET_CLASS = "net/p3pp3rf1y/sophisticatedcore/init/ModFluids.class"
HELPER = "PatchSophXpFluid"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSophXpFluid {
    static final String BFF = "net/neoforged/neoforge/fluids/BaseFlowingFluid";
    static final String NULL_LAMBDA_DESC = "()Lnet/minecraft/world/level/block/LiquidBlock;";

    static boolean returnsNullOnly(MethodNode m) {
        List<Integer> ops = new ArrayList<>();
        for (AbstractInsnNode i : m.instructions) if (i.getOpcode() >= 0) ops.add(i.getOpcode());
        return ops.equals(List.of(Opcodes.ACONST_NULL, Opcodes.ARETURN));
    }

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        Set<String> nullLambdas = new HashSet<>();
        for (MethodNode m : cn.methods)
            if (m.desc.equals(NULL_LAMBDA_DESC) && (m.access & Opcodes.ACC_STATIC) != 0 && returnsNullOnly(m)) nullLambdas.add(m.name);

        int changed = 0;
        boolean ctorSeen = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals(BFF) && mi.name.equals("<init>")) ctorSeen = true;
                if (!(i instanceof InvokeDynamicInsnNode d) || !d.name.equals("get") || !d.desc.equals("()Ljava/util/function/Supplier;")) continue;
                if (d.bsmArgs.length < 2 || !(d.bsmArgs[1] instanceof Handle h)) continue;
                if (!h.getOwner().equals(cn.name) || !h.getDesc().equals(NULL_LAMBDA_DESC) || !nullLambdas.contains(h.getName())) continue;
                m.instructions.set(i, new InsnNode(Opcodes.ACONST_NULL));
                changed++;
            }
        }
        if (!ctorSeen) throw new IllegalStateException("No BaseFlowingFluid.<init> in " + cn.name + " (class layout changed?)");
        if (changed == 0) { System.out.println("0"); return; }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println(changed);
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    key = prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
    needed = ("core", "tree", "util", "analysis")
    missing = [k for k in needed if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in needed)


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == TARGET_JAR:
            out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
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


def rewrite_jar(jar_path: Path, target: str, new_bytes: bytes) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes if info.filename == target else zin.read(info.filename)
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
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar_path: Path, cp: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            raise RuntimeError(f"{TARGET_CLASS} not found in {jar_path}")
        raw = z.read(TARGET_CLASS)
    cls_file = tmp / "ModFluids.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(["java", "-cp", cp, HELPER, str(cls_file)], capture_output=True, text=True, check=True)
    changed = int(res.stdout.strip())
    if changed == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({changed} null block supplier(s))")
        return 1
    new_bytes = cls_file.read_bytes()
    rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
    print(f"PATCHED: {jar_path} (ModFluids.class, {changed} supplier(s), {len(raw)} -> {len(new_bytes)} B)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_xp_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
