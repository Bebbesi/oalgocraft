#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for BUG B (the_bumblezone worldgen crash)
and all pack-wide MC 26.4 NoiseColumn.getBlock(int) null-dereference sites.

Root cause (MC 26.4 breaking change):
In Minecraft 26.4, NoiseColumn.SOLID was changed to `null` (while NoiseColumn.AIR is
Blocks.AIR.defaultBlockState()). Any structure/worldgen code calling NoiseColumn.getBlock(y)
and dereferencing the returned BlockState without a null check throws NullPointerException
whenever it samples a solid block during async chunk generation (Worker-Main), crashing
chunk generation and deadlocking server ticks/watchdog.

Full pack-wide ASM scan of all 215 mod JARs found 10 unguarded NoiseColumn.getBlock(int)
call sites across 4 JARs:
1. the_bumblezone-26.4.jar (BUG B — confirmed live crash, 4 sites):
   - com/telepathicgrunt/the_bumblezone/worldgen/structures/HoneyCaveRoomStructure.validSpot (2x)
   - com/telepathicgrunt/the_bumblezone/utils/GeneralUtils.getLowestLand (2x)
2. Worldgen-Suite-26.4.jar (4 sites):
   - com/craftix/medieval_end/mixin/JigsawStructureMix.getStructurePosition (1x — via non-mixin helper class)
   - net/adorabuild/structures/NetherJigsawStructure.findGenerationPoint (3x)
3. AlexsMobs-Suite-26.4.jar (1 site):
   - com/github/alexthe666/alexsmobs/world/AMWorldData.getWaterHeight (1x)
4. libraryferret-neoforge-26.4-5.0.1.jar (1 site):
   - io/github/jtorleonstudios/libraryferret/worldgen/structures/SimpleStructure.isEmptyFluidState (1x)

Each unguarded INVOKEVIRTUAL NoiseColumn.getBlock(I)BlockState is redirected to a static
helper returning `s != null ? s : Blocks.STONE.defaultBlockState()`, preserving exact MC 1.21
solid-block semantics (!isAir(), getFluidState().isEmpty(), isOpaque() == true).

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

BUMBLEZONE_CLASSES = (
    "com/telepathicgrunt/the_bumblezone/worldgen/structures/HoneyCaveRoomStructure.class",
    "com/telepathicgrunt/the_bumblezone/utils/GeneralUtils.class",
)

WORLDGEN_CLASSES = (
    "com/craftix/medieval_end/mixin/JigsawStructureMix.class",
    "net/adorabuild/structures/NetherJigsawStructure.class",
)
WORLDGEN_HELPER = "com/craftix/medieval_end/OalgoNoiseColumnCompat.class"

ALEXSMOBS_CLASSES = (
    "com/github/alexthe666/alexsmobs/world/AMWorldData.class",
)

LIBRARYFERRET_CLASSES = (
    "io/github/jtorleonstudios/libraryferret/worldgen/structures/SimpleStructure.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class NoiseColumnPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String NOISE_COL = "net/minecraft/world/level/levelgen/NoiseColumn";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String GET_BLOCK_DESC = "(I)Lnet/minecraft/world/level/block/state/BlockState;";
    static final String SAFE_DESC = "(Lnet/minecraft/world/level/levelgen/NoiseColumn;I)Lnet/minecraft/world/level/block/state/BlockState;";
    static final String HELPER_NAME = "oalgo$safeGetBlock";
    static final String MIXIN_HELPER_CLASS = "com/craftix/medieval_end/OalgoNoiseColumnCompat";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: NoiseColumnPatcher <check|apply> <bumblezone|worldgen|alexsmobs|libraryferret> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = 0;
        switch (target) {
            case "bumblezone" -> {
                pending += patchDirect(inDir, outDir,
                    "com/telepathicgrunt/the_bumblezone/worldgen/structures/HoneyCaveRoomStructure.class",
                    "validSpot", 2, checkOnly);
                pending += patchDirect(inDir, outDir,
                    "com/telepathicgrunt/the_bumblezone/utils/GeneralUtils.class",
                    "getLowestLand", 2, checkOnly);
            }
            case "worldgen" -> {
                pending += patchViaExternalHelper(inDir, outDir,
                    "com/craftix/medieval_end/mixin/JigsawStructureMix.class",
                    "getStructurePosition", 1, MIXIN_HELPER_CLASS, checkOnly);
                pending += patchDirect(inDir, outDir,
                    "net/adorabuild/structures/NetherJigsawStructure.class",
                    "findGenerationPoint", 3, checkOnly);
            }
            case "alexsmobs" -> {
                pending += patchDirect(inDir, outDir,
                    "com/github/alexthe666/alexsmobs/world/AMWorldData.class",
                    "getWaterHeight", 1, checkOnly);
            }
            case "libraryferret" -> {
                pending += patchDirect(inDir, outDir,
                    "io/github/jtorleonstudios/libraryferret/worldgen/structures/SimpleStructure.class",
                    "isEmptyFluidState", 1, checkOnly);
            }
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
            }
        }
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode buildSafeGetBlockMethod(int access) {
        MethodNode mn = new MethodNode(access, HELPER_NAME, SAFE_DESC, null, null);
        LabelNode lNonNull = new LabelNode();
        InsnList il = mn.instructions;
        // BlockState s = col.getBlock(y);
        // if (s != null) return s;
        // return Blocks.STONE.defaultBlockState();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NOISE_COL, "getBlock", GET_BLOCK_DESC, false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "STONE", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{BLOCK_STATE}));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    static byte[] buildExternalHelperClass(String internalName) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = internalName;
        cn.superName = "java/lang/Object";
        cn.methods.add(buildSafeGetBlockMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC));
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static MethodNode findMethodByName(ClassNode cn, String methodName) {
        MethodNode found = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(methodName)) {
                if (found != null) {
                    throw new IllegalStateException("Ambiguous method name " + methodName);
                }
                found = mn;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing method " + methodName);
        }
        return found;
    }

    static int patchDirect(Path inDir, Path outDir, String rel, String methodName, int expectedSites, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);
        MethodNode mn;
        try {
            mn = findMethodByName(cn, methodName);
        } catch (IllegalStateException ex) {
            System.err.println("PRECOND_FAIL [" + rel + "]: " + ex.getMessage());
            System.exit(RC_PRECOND_FAIL);
            return 0;
        }
        boolean hasHelper = cn.methods.stream().anyMatch(m -> HELPER_NAME.equals(m.name) && SAFE_DESC.equals(m.desc));
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && NOISE_COL.equals(mi.owner)
                    && "getBlock".equals(mi.name) && GET_BLOCK_DESC.equals(mi.desc)) {
                    orig++;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                    && HELPER_NAME.equals(mi.name) && SAFE_DESC.equals(mi.desc)) {
                    fixed++;
                }
            }
        }
        if (hasHelper && orig == 0 && fixed == expectedSites) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (hasHelper || orig != expectedSites || fixed != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "." + methodName + "]: expected orig=" + expectedSites
                + " found orig=" + orig + " fixed=" + fixed + " hasHelper=" + hasHelper);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && NOISE_COL.equals(mi.owner) && "getBlock".equals(mi.name) && GET_BLOCK_DESC.equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = HELPER_NAME;
                mi.desc = SAFE_DESC;
                mi.itf = false;
            }
        }
        cn.methods.add(buildSafeGetBlockMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC));
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    static int patchViaExternalHelper(Path inDir, Path outDir, String rel, String methodName, int expectedSites, String helperInternal, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        String helperRel = helperInternal + ".class";
        boolean helperExists = Files.exists(inDir.resolve(helperRel));

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);
        MethodNode mn;
        try {
            mn = findMethodByName(cn, methodName);
        } catch (IllegalStateException ex) {
            System.err.println("PRECOND_FAIL [" + rel + "]: " + ex.getMessage());
            System.exit(RC_PRECOND_FAIL);
            return 0;
        }
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && NOISE_COL.equals(mi.owner)
                    && "getBlock".equals(mi.name) && GET_BLOCK_DESC.equals(mi.desc)) {
                    orig++;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && helperInternal.equals(mi.owner)
                    && HELPER_NAME.equals(mi.name) && SAFE_DESC.equals(mi.desc)) {
                    fixed++;
                }
            }
        }
        if (helperExists && orig == 0 && fixed == expectedSites) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (orig != expectedSites || fixed != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "." + methodName + "]: expected orig=" + expectedSites
                + " found orig=" + orig + " fixed=" + fixed + " helperExists=" + helperExists);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && NOISE_COL.equals(mi.owner) && "getBlock".equals(mi.name) && GET_BLOCK_DESC.equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = helperInternal;
                mi.name = HELPER_NAME;
                mi.desc = SAFE_DESC;
                mi.itf = false;
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());

        Path helperOut = outDir.resolve(helperRel);
        Files.createDirectories(helperOut.getParent());
        Files.write(helperOut, buildExternalHelperClass(helperInternal));
        System.out.println("PATCHED_CLASS " + rel + " + " + helperRel);
        return 1;
    }
}
'''


def find_jdk_bin() -> pathlib.Path:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        p = pathlib.Path(java_home) / "bin"
        if (p / "javac.exe").exists() or (p / "javac").exists():
            return p
    for root in [
        pathlib.Path(r"C:\Program Files\Eclipse Adoptium"),
        pathlib.Path(r"C:\Program Files\Java"),
    ]:
        if root.is_dir():
            for d in sorted(root.iterdir(), reverse=True):
                b = d / "bin"
                if (b / "javac.exe").exists():
                    return b
    javac = shutil.which("javac")
    if javac:
        return pathlib.Path(javac).parent
    raise RuntimeError("No JDK found (set JAVA_HOME)")


def find_asm_cp(asm_dir: str | None) -> str:
    dirs: list[pathlib.Path] = []
    if asm_dir:
        dirs.append(pathlib.Path(asm_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    dirs.append(pathlib.Path.home() / ".gradle" / "caches")
    for d in dirs:
        if not d.is_dir():
            continue
        jars = sorted(
            {
                str(p)
                for p in d.rglob("asm*-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            }
        )
        if any("asm-tree-9." in j for j in jars) and any(
            os.path.basename(j).startswith("asm-9.") for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"No OW2 ASM 9.x jars found; pass --asm-dir (searched {dirs[:2]})")


def detect_target(jar_path: pathlib.Path) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if all(c in names for c in BUMBLEZONE_CLASSES):
        return "bumblezone", BUMBLEZONE_CLASSES, ()
    if all(c in names for c in WORLDGEN_CLASSES):
        return "worldgen", WORLDGEN_CLASSES, (WORLDGEN_HELPER,)
    if all(c in names for c in ALEXSMOBS_CLASSES):
        return "alexsmobs", ALEXSMOBS_CLASSES, ()
    if all(c in names for c in LIBRARYFERRET_CLASSES):
        return "libraryferret", LIBRARYFERRET_CLASSES, ()
    raise RuntimeError(f"Unrecognized target JAR (missing expected NoiseColumn classes): {jar_path}")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            by_name: dict[str, tuple[int, bytes]] = {}
            for info in zin.infolist():
                if info.is_dir():
                    continue
                by_name[info.filename] = (info.compress_type, zin.read(info.filename))
            for k, v in replacements.items():
                ctype = by_name[k][0] if k in by_name else zipfile.ZIP_DEFLATED
                by_name[k] = (ctype, v)
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for name in sorted(by_name.keys()):
                    ctype, data = by_name[name]
                    zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                    zi.compress_type = ctype
                    zi.external_attr = 0o644 << 16
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="BUG B & pack-wide MC 26.4 NoiseColumn.getBlock null-safety patcher")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches in-place deterministically")
    mode.add_argument("--check", action="store_true", help="Check whether patches are already applied")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("paths", nargs="+", help="Target JAR paths (the_bumblezone, Worldgen-Suite, AlexsMobs-Suite, libraryferret)")
    args = ap.parse_args()

    jdk = find_jdk_bin()
    javac = str(jdk / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_cp(args.asm_dir)

    overall_pending = 0
    with tempfile.TemporaryDirectory(prefix="noisecol_patch_") as td:
        td_path = pathlib.Path(td)
        src = td_path / "NoiseColumnPatcher.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        build_dir = td_path / "build"
        build_dir.mkdir()
        subprocess.run([javac, "-cp", asm_cp, "-d", str(build_dir), str(src)], check=True)
        run_cp = f"{build_dir}{os.pathsep}{asm_cp}"

        for raw_p in args.paths:
            jar_path = pathlib.Path(raw_p)
            if not jar_path.is_file():
                print(f"ERROR: missing JAR {jar_path}", file=sys.stderr)
                return 2
            try:
                target, classes, opt_classes = detect_target(jar_path)
            except RuntimeError as ex:
                print(f"PRECOND_FAIL: {ex}", file=sys.stderr)
                return 2

            in_dir = td_path / f"in_{target}_{jar_path.stem}"
            out_dir = td_path / f"out_{target}_{jar_path.stem}"
            in_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for cls in (*classes, *opt_classes):
                    if cls in names:
                        dst = in_dir / cls
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        dst.write_bytes(zf.read(cls))

            sub_mode = "check" if args.check else "apply"
            res = subprocess.run(
                [java, "-cp", run_cp, "NoiseColumnPatcher", sub_mode, target, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if res.stdout:
                print(res.stdout.rstrip())
            if res.stderr:
                print(res.stderr.rstrip(), file=sys.stderr)
            if res.returncode == 2:
                return 2
            if res.returncode not in (0, 1):
                return res.returncode

            if args.check:
                if res.returncode == 1:
                    overall_pending += 1
            else:
                replacements: dict[str, bytes] = {}
                for cls in (*classes, *opt_classes):
                    p = out_dir / cls
                    if p.exists():
                        replacements[cls] = p.read_bytes()
                if replacements:
                    rewrite_jar_deterministic(jar_path, replacements)
                    print(f"APPLIED {jar_path.name} ({target}): {len(replacements)} classes updated | sha256={sha256_file(jar_path)}")
                else:
                    print(f"NOOP {jar_path.name} ({target}): already patched | sha256={sha256_file(jar_path)}")

    if args.check and overall_pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
