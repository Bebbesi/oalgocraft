#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Titanium-Suite Wave C4 optimizations (#3159 /boost Wave C4).

Fixes (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS, zero FrameNode changes):
1. Replaces `Set.parallelStream()` with `Set.stream()` in
   `com/hrznstudio/titanium/json/JsonLoader#apply` to eliminate ForkJoinPool contention during
   datapack reload.
2. Emits `com/hrznstudio/titanium/OalgoTitaniumCache.class` with
   `public static final net.minecraft.core.Direction[] DIRECTIONS = Direction.values();` and
   rewrites every non-<clinit> `Direction.values()` callsite across `com/hrznstudio/titanium/**`,
   `com/buuz135/industrial/**`, and `com/buuz135/functionalstorage/**` to `GETSTATIC`.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Titanium-Suite-26.4.jar")
HELPER_CLASS = "com/hrznstudio/titanium/OalgoTitaniumCache.class"
JSON_LOADER_CLASS = "com/hrznstudio/titanium/json/JsonLoader.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchTitaniumWaveC4 {
    private static final String HELPER = "com/hrznstudio/titanium/OalgoTitaniumCache";
    private static final String JSON_LOADER = "com/hrznstudio/titanium/json/JsonLoader";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "DIRECTIONS", DIR_ARR, null, null));

        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        List<Path> classFiles = new ArrayList<>();
        try (var stream = Files.walk(inDir)) {
            stream.filter(p -> p.toString().endsWith(".class")).forEach(classFiles::add);
        }
        classFiles.sort(Comparator.comparing(p -> inDir.relativize(p).toString().replace('\\', '/')));

        int unpatchedDir = 0;
        int patchedDir = 0;
        int unpatchedPs = 0;
        int patchedPs = 0;
        int patchedClasses = 0;
        boolean hasHelper = Files.exists(inDir.resolve(HELPER + ".class"));

        for (Path p : classFiles) {
            String rel = inDir.relativize(p).toString().replace('\\', '/');
            if (rel.equals(HELPER + ".class")) continue;
            byte[] bytes = Files.readAllBytes(p);
            ClassReader cr = new ClassReader(bytes);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            boolean modified = false;
            for (MethodNode mn : cn.methods) {
                if (mn.instructions == null || mn.name.equals("<clinit>")) continue;
                boolean isJsonApply = cn.name.equals(JSON_LOADER) && mn.name.equals("apply")
                        && mn.desc.equals("(Ljava/util/Map;Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)V");
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode m
                            && m.getOpcode() == Opcodes.INVOKESTATIC
                            && m.owner.equals(DIR)
                            && m.name.equals("values")
                            && m.desc.equals("()" + DIR_ARR)) {
                        unpatchedDir++;
                        if (mode.equals("--apply")) {
                            FieldInsnNode get = new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", DIR_ARR);
                            mn.instructions.set(m, get);
                            insn = get;
                            patchedDir++;
                            modified = true;
                        }
                    } else if (insn instanceof FieldInsnNode f
                            && f.getOpcode() == Opcodes.GETSTATIC
                            && f.owner.equals(HELPER)
                            && f.name.equals("DIRECTIONS")
                            && f.desc.equals(DIR_ARR)) {
                        patchedDir++;
                    } else if (isJsonApply && insn instanceof MethodInsnNode m
                            && m.owner.equals("java/util/Set")
                            && m.desc.equals("()Ljava/util/stream/Stream;")) {
                        if (m.name.equals("parallelStream")) {
                            unpatchedPs++;
                            if (mode.equals("--apply")) {
                                m.name = "stream";
                                patchedPs++;
                                modified = true;
                            }
                        } else if (m.name.equals("stream")) {
                            patchedPs++;
                        }
                    }
                }
            }

            if (mode.equals("--apply") && modified) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, cw.toByteArray());
                patchedClasses++;
            }
        }

        if (mode.equals("--check")) {
            if (hasHelper && unpatchedDir == 0 && unpatchedPs == 0 && patchedDir > 0 && patchedPs > 0) {
                System.out.println("ALREADY_PATCHED (dir_sites=" + patchedDir + ", stream_sites=" + patchedPs + ")");
                System.exit(0);
            }
            if (unpatchedDir > 0 || unpatchedPs > 0) {
                System.out.println("NEEDS_PATCH (unpatched_dir=" + unpatchedDir + ", unpatched_ps=" + unpatchedPs + ", has_helper=" + hasHelper + ")");
                System.exit(1);
            }
            System.err.println("UNEXPECTED: missing expected Titanium targets");
            System.exit(2);
        }

        if (mode.equals("--apply")) {
            if (hasHelper && unpatchedDir == 0 && unpatchedPs == 0 && patchedDir > 0 && patchedPs > 0) {
                System.out.println("NOOP_ALREADY_PATCHED (dir_sites=" + patchedDir + ", stream_sites=" + patchedPs + ")");
                System.exit(0);
            }
            if (unpatchedDir == 0 && unpatchedPs == 0 && !hasHelper) {
                System.err.println("UNEXPECTED: missing expected Titanium targets");
                System.exit(2);
            }
            Path helperDst = outDir.resolve(HELPER + ".class");
            Files.createDirectories(helperDst.getParent());
            Files.write(helperDst, buildHelper());
            System.out.println("PATCHED Titanium (classes=" + patchedClasses + ", dir_sites=" + patchedDir + ", stream_sites=" + patchedPs + ")");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_asm_cp() -> str:
    candidates = [
        Path(r"C:\oalgocraft\_qa_museum\srv_after_v5_test\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    for base in candidates:
        if not base.is_dir():
            continue
        jars = sorted(base.rglob("asm*.jar"))
        asm_core = [str(j) for j in jars if j.name.startswith(("asm-9.", "asm-tree-9."))]
        if len(asm_core) >= 2:
            return os.pathsep.join(asm_core)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm + asm-tree)")


def is_target_entry(name: str) -> bool:
    if not name.endswith(".class") or name.startswith("META-INF/"):
        return False
    return (
        name.startswith("com/hrznstudio/titanium/")
        or name.startswith("com/buuz135/industrial/")
        or name.startswith("com/buuz135/functionalstorage/")
    )


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    written = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for zi in zin.infolist():
            if zi.filename in updates:
                nzi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, updates[zi.filename])
                written.add(zi.filename)
            else:
                data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if (zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"))
                    else zi.compress_type
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
        for name in sorted(updates.keys()):
            if name not in written:
                nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, updates[name])
    os.replace(tmp_jar, jar_path)


def run_patch(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if JSON_LOADER_CLASS not in names:
            print(f"ERROR: {JSON_LOADER_CLASS} not found in {jar_path}", file=sys.stderr)
            return 2

        with tempfile.TemporaryDirectory(prefix="titanium_c4_") as td:
            td_path = Path(td)
            in_dir = td_path / "in"
            out_dir = td_path / "out"
            in_dir.mkdir()
            for name in sorted(names):
                if is_target_entry(name):
                    dst = in_dir / name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(name))

            java_src = td_path / "PatchTitaniumWaveC4.java"
            java_src.write_text(JAVA_HELPER, encoding="utf-8")
            cp = find_asm_cp()

            c = subprocess.run(
                ["javac", "-cp", cp, str(java_src)],
                capture_output=True,
                text=True,
            )
            if c.returncode != 0:
                print(c.stderr, file=sys.stderr)
                return 2

            r = subprocess.run(
                ["java", "-cp", f"{td_path}{os.pathsep}{cp}", "PatchTitaniumWaveC4", mode, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if r.stdout:
                print(r.stdout.strip())
            if r.stderr:
                print(r.stderr.strip(), file=sys.stderr)
            if r.returncode != 0 or mode == "--check":
                return r.returncode

            updates: dict[str, bytes] = {}
            for p in sorted(out_dir.rglob("*.class")):
                rel = p.relative_to(out_dir).as_posix()
                updates[rel] = p.read_bytes()

    if updates:
        rewrite_jar(jar_path, updates)
        print(f"WROTE {len(updates)} entries -> {jar_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    return run_patch(args.jar, "--apply" if args.apply else "--check")


if __name__ == "__main__":
    sys.exit(main())
