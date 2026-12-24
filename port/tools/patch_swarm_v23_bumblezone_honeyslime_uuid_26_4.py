#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for The Bumblezone HoneySlimeEntity duplicate UUID WARN (#3085).

Fixes live dedicated-server entity split WARN:
  [Server thread/WARN] [net.minecraft.world.level.entity.PersistentEntitySectionManager/]:
    UUID of added entity already exists: HoneySlimeEntity[...]

Root cause:
- In MC 26.4, `Mob.convertTo(EntityType, ConversionParams(SPLIT_ON_DEATH, ...), ...)` already calls
  `ServerLevel.addFreshEntity(child)` internally.
- `HoneySlimeEntity.remove(Entity$RemovalReason)` collects the returned children into an `ArrayList`
  and then calls `children.forEach(this.level()::addFreshEntity)` a second time, re-adding each split
  baby slime with an already-registered UUID.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
- Removes the redundant `children.forEach(this.level()::addFreshEntity)` block immediately following
  `PlatformService.shouldMobSplit(...)` (`ifeq L225`) in `HoneySlimeEntity.remove` (zero StackMapTable changes).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\the_bumblezone-26.4.jar")
TARGET_CLASS = "com/telepathicgrunt/the_bumblezone/entities/mobs/HoneySlimeEntity.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchBumblezoneHoneySlimeUuid {
    private static final String TARGET_NAME = "remove";
    private static final String TARGET_DESC = "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V";
    private static final String PLATFORM_SVC = "com/telepathicgrunt/the_bumblezone/services/PlatformService";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        // Locate: invokeinterface PlatformService.shouldMobSplit -> ifeq L_after
        JumpInsnNode ifeq = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && PLATFORM_SVC.equals(mi.owner)
                    && "shouldMobSplit".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ifeq = ji;
                    break;
                }
            }
        }
        if (ifeq == null) {
            System.err.println("PATTERN_NOT_FOUND shouldMobSplit");
            System.exit(2);
        }

        // Collect all real instructions between ifeq and ifeq.label
        List<AbstractInsnNode> between = new ArrayList<>();
        boolean hasForEach = false;
        for (AbstractInsnNode cur = ifeq.getNext(); cur != null && cur != ifeq.label; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) {
                between.add(cur);
                if (cur instanceof MethodInsnNode mi && "forEach".equals(mi.name)) {
                    hasForEach = true;
                }
            }
        }

        boolean alreadyPatched = between.isEmpty();
        if (!alreadyPatched && !hasForEach) {
            System.err.println("UNEXPECTED_BODY_BETWEEN_SHOULDMOBSPLIT_AND_TARGET");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED HoneySlimeEntity.remove (duplicate addFreshEntity removed)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH HoneySlimeEntity.remove (insns=" + between.size() + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED HoneySlimeEntity.remove");
                System.exit(0);
            }
            for (AbstractInsnNode insn : between) {
                target.instructions.remove(insn);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED HoneySlimeEntity.remove (removed " + between.size() + " insns)");
            System.exit(0);
        }
        System.exit(2);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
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


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="bz_slime_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchBumblezoneHoneySlimeUuid.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchBumblezoneHoneySlimeUuid", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
