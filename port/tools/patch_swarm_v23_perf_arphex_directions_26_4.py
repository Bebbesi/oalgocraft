#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Arphex mob entity Direction.values() clones (#3136 /boost Wave B3).

Eliminates per-tick `Direction.values()` array clones across all 15 `net/arphex/entity/*Entity.class`
mob classes.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
- Emits `net/arphex/OalgoArphexCache.class` with `public static final Direction[] DIRECTIONS = Direction.values();`.
- Replaces every `INVOKESTATIC net/minecraft/core/Direction.values()()[Lnet/minecraft/core/Direction;`
  callsite in `net/arphex/entity/*.class` (outside `<clinit>`) with
  `GETSTATIC net/arphex/OalgoArphexCache.DIRECTIONS [Lnet/minecraft/core/Direction;` (zero StackMapTable changes).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
HELPER_CLASS = "net/arphex/OalgoArphexCache.class"
ENTITY_PREFIX = "net/arphex/entity/"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchArphexDirections {
    private static final String HELPER = "net/arphex/OalgoArphexCache";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";

    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "DIRECTIONS", DIR_ARR, null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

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
        try (var s = Files.list(inDir)) {
            s.filter(p -> p.getFileName().toString().endsWith(".class")).sorted().forEach(files::add);
        }
        if (files.isEmpty()) {
            System.err.println("NO_ENTITY_CLASSES");
            System.exit(2);
        }

        int unpatched = 0;
        int patched = 0;
        int modClasses = 0;

        for (Path p : files) {
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, 0);
            int local = 0;
            for (MethodNode mn : cn.methods) {
                if ("<clinit>".equals(mn.name)) continue;
                for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; ) {
                    AbstractInsnNode nxt = i.getNext();
                    if (i instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && DIR.equals(mi.owner)
                            && "values".equals(mi.name)
                            && ("()" + DIR_ARR).equals(mi.desc)) {
                        unpatched++;
                        if ("apply".equals(mode)) {
                            mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
                            local++;
                        }
                    } else if (i instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && HELPER.equals(fi.owner)
                            && "DIRECTIONS".equals(fi.name)) {
                        patched++;
                    }
                    i = nxt;
                }
            }
            if ("apply".equals(mode) && local > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outDir.resolve(p.getFileName()), cw.toByteArray());
                modClasses++;
            }
        }

        if ("check".equals(mode)) {
            if (helperOk && unpatched == 0 && patched > 0) {
                System.out.println("ALREADY_PATCHED arphex entities (sites=" + patched + ")");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH arphex entities (unpatched=" + unpatched + ", patched=" + patched + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (helperOk && unpatched == 0 && patched > 0) {
                System.out.println("NOOP_ALREADY_PATCHED arphex entities (sites=" + patched + ")");
                System.exit(0);
            }
            Files.write(outHelper, expectedHelper);
            System.out.println("PATCHED arphex entities (classes=" + modClasses + ", sites=" + unpatched + ")");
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
        ent_entries = sorted(n for n in names if n.startswith(ENTITY_PREFIX) and n.endswith(".class") and "/" not in n[len(ENTITY_PREFIX):])
        if not ent_entries:
            print(f"ERROR: missing {ENTITY_PREFIX}*.class", file=sys.stderr)
            return 2
        ent_bytes = {n: z.read(n) for n in ent_entries}
        helper_bytes = z.read(HELPER_CLASS) if HELPER_CLASS in names else None

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="arph_dir_") as td:
        td_path = Path(td)
        in_dir = td_path / "in"
        out_dir = td_path / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        for entry, data in ent_bytes.items():
            (in_dir / Path(entry).name).write_bytes(data)
        in_helper = td_path / "in_helper.class"
        out_helper = td_path / "out_helper.class"
        if helper_bytes is not None:
            in_helper.write_bytes(helper_bytes)

        src_file = td_path / "PatchArphexDirections.java"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchArphexDirections", mode, str(in_dir), str(out_dir), str(in_helper), str(out_helper)],
            capture_output=True, text=True,
        )
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply and out_helper.is_file():
            replacements: dict[str, bytes] = {HELPER_CLASS: out_helper.read_bytes()}
            for p in out_dir.glob("*.class"):
                replacements[f"{ENTITY_PREFIX}{p.name}"] = p.read_bytes()
            rewrite_jar(args.jar, replacements)
            print(f"WROTE {len(replacements)} entries -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
