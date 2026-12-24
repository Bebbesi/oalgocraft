#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for IronFurnaces BlockIronFurnaceTileBase (#3121 /boost Wave A).

Eliminates 11 per-tick `Direction.values()` array clones in `BlockIronFurnaceTileBase` (4 inside `tick` alone).

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
- Adds `private static final Direction[] OALGO$DIRECTIONS = Direction.values();` initialized in `<clinit>`.
- Replaces all `INVOKESTATIC net/minecraft/core/Direction.values()()[Lnet/minecraft/core/Direction;`
  callsites outside `<clinit>` with `GETSTATIC BlockIronFurnaceTileBase.OALGO$DIRECTIONS` (zero StackMapTable changes).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\QoL-Bundle-26.4.jar")
TARGET_CLASS = "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchIronFurnacesDirections {
    private static final String OWNER = "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase";
    private static final String FIELD_NAME = "OALGO$DIRECTIONS";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (FIELD_NAME.equals(fn.name) && DIR_ARR.equals(fn.desc)) hasField = true;
        }
        MethodNode mClinit = null;
        int unpatched = 0;
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                mClinit = mn;
                continue;
            }
            for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && DIR.equals(mi.owner)
                        && "values".equals(mi.name)
                        && ("()" + DIR_ARR).equals(mi.desc)) {
                    unpatched++;
                } else if (i instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && OWNER.equals(fi.owner)
                        && FIELD_NAME.equals(fi.name)) {
                    patched++;
                }
            }
        }

        if (unpatched == 0 && patched == 0) {
            System.err.println("PATTERN_NOT_FOUND Direction.values()");
            System.exit(2);
        }

        boolean alreadyPatched = hasField && unpatched == 0 && patched > 0;

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED BlockIronFurnaceTileBase (cached Direction.VALUES sites=" + patched + ")");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH BlockIronFurnaceTileBase (unpatched=" + unpatched + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED BlockIronFurnaceTileBase");
                System.exit(0);
            }
            if (!hasField) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, FIELD_NAME, DIR_ARR, null, null));
            }
            if (mClinit == null) {
                mClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                mClinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
                mClinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, DIR_ARR));
                mClinit.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mClinit);
            } else {
                boolean clinitSets = false;
                for (AbstractInsnNode i = mClinit.instructions.getFirst(); i != null; i = i.getNext()) {
                    if (i instanceof FieldInsnNode fi && OWNER.equals(fi.owner) && FIELD_NAME.equals(fi.name)) {
                        clinitSets = true;
                        break;
                    }
                }
                if (!clinitSets) {
                    InsnList init = new InsnList();
                    init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
                    init.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, DIR_ARR));
                    mClinit.instructions.insert(init);
                }
            }

            int replaced = 0;
            for (MethodNode mn : cn.methods) {
                if ("<clinit>".equals(mn.name)) continue;
                for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; ) {
                    AbstractInsnNode nxt = i.getNext();
                    if (i instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && DIR.equals(mi.owner)
                            && "values".equals(mi.name)
                            && ("()" + DIR_ARR).equals(mi.desc)) {
                        mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, DIR_ARR));
                        replaced++;
                    }
                    i = nxt;
                }
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED BlockIronFurnaceTileBase (replaced=" + replaced + " Direction.values() sites)");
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

    with tempfile.TemporaryDirectory(prefix="if_dir_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchIronFurnacesDirections.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchIronFurnacesDirections", mode, str(in_file)]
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
