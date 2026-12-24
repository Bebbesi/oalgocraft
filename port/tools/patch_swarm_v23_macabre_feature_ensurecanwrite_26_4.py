#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Macabre worldgen features (#3066 Track E).

Fixes live dedicated-server worldgen ERROR:
  [Worker-Main/ERROR] [net.minecraft.util.DevUtil/]: Detected setBlock in a far chunk [-2, -18],
  status: minecraft:features, currently generating: ResourceKey[minecraft:worldgen/placed_feature / macabre:moldstone_feature]

Root cause:
- All 13 `com/curseforge/macabrefix/*Feature.class` classes (including `MoldBiomeFeature`, which uses
  radius 13..18) call `WorldGenLevel.setBlock(BlockPos, BlockState, int)` without checking
  `WorldGenLevel.ensureCanWrite(BlockPos)`, causing out-of-region `setBlock` ERRORs whenever a feature
  spawns near a chunk border.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Emits `com/curseforge/macabrefix/OalgoSafeWorldGen.class` with
  `safeSetBlock(WorldGenLevel, BlockPos, BlockState, int)Z` that checks
  `level != null && pos != null && level.ensureCanWrite(pos)` before delegating to `level.setBlock(...)`.
- Rewrites every `INVOKEINTERFACE net/minecraft/world/level/WorldGenLevel.setBlock` callsite across all
  `com/curseforge/macabrefix/*Feature.class` classes to `INVOKESTATIC OalgoSafeWorldGen.safeSetBlock`
  (zero stackmap changes in any feature class).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\macabre-26.4.jar")
HELPER_CLASS = "com/curseforge/macabrefix/OalgoSafeWorldGen.class"
FEATURE_PREFIX = "com/curseforge/macabrefix/"
FEATURE_SUFFIX = "Feature.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchMacabreEnsureCanWrite {
    private static final String HELPER_OWNER = "com/curseforge/macabrefix/OalgoSafeWorldGen";
    private static final String HELPER_NAME = "safeSetBlock";
    private static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    private static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String SET_BLOCK_DESC = "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z";
    private static final String HELPER_DESC = "(L" + WGL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z";

    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER_OWNER;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode notWgr = new LabelNode();
        LabelNode doSet = new LabelNode();
        LabelNode falseLbl = new LabelNode();
        InsnList insns = mn.instructions;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, falseLbl));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, falseLbl));
        // Silent check on WorldGenRegion to avoid DevUtil.logAndPauseIfInIde inside ensureCanWrite
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, notWgr));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BLOCK_POS + ";)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, falseLbl));
        insns.add(new JumpInsnNode(Opcodes.GOTO, doSet));
        insns.add(notWgr);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "ensureCanWrite", "(L" + BLOCK_POS + ";)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, falseLbl));
        insns.add(doSet);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "setBlock", SET_BLOCK_DESC, true));
        insns.add(new InsnNode(Opcodes.IRETURN));
        insns.add(falseLbl);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Path inHelper = Paths.get(args[3]);
        Path outHelper = Paths.get(args[4]);

        byte[] expectedHelper = buildHelperClass();
        boolean helperOk = Files.isRegularFile(inHelper) && Arrays.equals(Files.readAllBytes(inHelper), expectedHelper);

        List<Path> files = new ArrayList<>();
        try (var stream = Files.list(inDir)) {
            stream.filter(p -> p.getFileName().toString().endsWith(".class")).sorted().forEach(files::add);
        }
        if (files.isEmpty()) {
            System.err.println("NO_FEATURE_CLASSES");
            System.exit(2);
        }

        int unpatchedSites = 0;
        int patchedSites = 0;
        int modifiedClasses = 0;

        for (Path p : files) {
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, 0);
            int localChanged = 0;
            for (MethodNode mn : cn.methods) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                                && WGL.equals(mi.owner)
                                && "setBlock".equals(mi.name)
                                && SET_BLOCK_DESC.equals(mi.desc)) {
                            unpatchedSites++;
                            if ("apply".equals(mode)) {
                                mi.setOpcode(Opcodes.INVOKESTATIC);
                                mi.owner = HELPER_OWNER;
                                mi.name = HELPER_NAME;
                                mi.desc = HELPER_DESC;
                                mi.itf = false;
                                localChanged++;
                            }
                        } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                                && HELPER_OWNER.equals(mi.owner)
                                && HELPER_NAME.equals(mi.name)
                                && HELPER_DESC.equals(mi.desc)) {
                            patchedSites++;
                        }
                    }
                }
            }
            if ("apply".equals(mode) && localChanged > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outDir.resolve(p.getFileName()), cw.toByteArray());
                modifiedClasses++;
            }
        }

        if ("check".equals(mode)) {
            if (helperOk && unpatchedSites == 0 && patchedSites > 0) {
                System.out.println("ALREADY_PATCHED macabrefix features (sites=" + patchedSites + ")");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH macabrefix features (unpatched=" + unpatchedSites + ", patched=" + patchedSites + ", helperOk=" + helperOk + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (helperOk && unpatchedSites == 0 && patchedSites > 0) {
                System.out.println("NOOP_ALREADY_PATCHED macabrefix features (sites=" + patchedSites + ")");
                System.exit(0);
            }
            Files.write(outHelper, expectedHelper);
            System.out.println("PATCHED macabrefix features (modifiedClasses=" + modifiedClasses + ", sites=" + unpatchedSites + ")");
            System.exit(0);
        }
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
        names = z.namelist()
        feat_entries = sorted(n for n in names if n.startswith(FEATURE_PREFIX) and n.endswith(FEATURE_SUFFIX))
        if not feat_entries:
            print(f"ERROR: missing {FEATURE_PREFIX}*{FEATURE_SUFFIX}", file=sys.stderr)
            return 2
        feat_bytes = {n: z.read(n) for n in feat_entries}
        helper_bytes = z.read(HELPER_CLASS) if HELPER_CLASS in names else None

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="macabre_ecw_") as td:
        td_path = Path(td)
        in_dir = td_path / "in"
        out_dir = td_path / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        for entry, data in feat_bytes.items():
            (in_dir / Path(entry).name).write_bytes(data)
        in_helper = td_path / "in_helper.class"
        out_helper = td_path / "out_helper.class"
        if helper_bytes is not None:
            in_helper.write_bytes(helper_bytes)

        src_file = td_path / "PatchMacabreEnsureCanWrite.java"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchMacabreEnsureCanWrite", mode, str(in_dir), str(out_dir), str(in_helper), str(out_helper)],
            capture_output=True, text=True,
        )
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply and out_helper.is_file():
            replacements: dict[str, bytes] = {HELPER_CLASS: out_helper.read_bytes()}
            for p in out_dir.glob("*.class"):
                replacements[f"{FEATURE_PREFIX}{p.name}"] = p.read_bytes()
            rewrite_jar(args.jar, replacements)
            print(f"WROTE {len(replacements)} entries -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
