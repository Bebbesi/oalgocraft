#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Spelunkery BlockStripeFeature#place (#3136 /boost Wave B3).

Eliminates ~432.0 MB worldgen allocation storm from `new BlockPos(x, y, z)` inside the triple (x,y,z)
chunk loop (~49,152 BlockPos allocations per chunk).

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Adds `private static final ThreadLocal<BlockPos$MutableBlockPos> OALGO$POS = new ThreadLocal<>()`
  and `private static BlockPos oalgo$pos(int x, int y, int z)` reusing a per-thread `MutableBlockPos`.
- Replaces `new BlockPos; dup; <x>; <y>; <z>; invokespecial BlockPos.<init>(III)V` inside `place(...)`
  with `<x>; <y>; <z>; invokestatic BlockStripeFeature.oalgo$pos(III)Lnet/minecraft/core/BlockPos;`
  (zero StackMapTable changes in `place`).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
TARGET_CLASS = "com/ordana/spelunkery/worldgen/features/BlockStripeFeature.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchSpelunkeryBlockStripe {
    private static final String OWNER = "com/ordana/spelunkery/worldgen/features/BlockStripeFeature";
    private static final String FIELD_NAME = "OALGO$POS";
    private static final String HELPER_NAME = "oalgo$pos";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String HELPER_DESC = "(III)L" + BLOCK_POS + ";";

    private static MethodNode buildHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode hasPos = new LabelNode();
        InsnList insns = mn.instructions;
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, "Ljava/lang/ThreadLocal;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, MUTABLE_POS));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, hasPos));
        insns.add(new TypeInsnNode(Opcodes.NEW, MUTABLE_POS));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, "Ljava/lang/ThreadLocal;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        insns.add(hasPos);
        insns.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{MUTABLE_POS}, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (FIELD_NAME.equals(fn.name)) hasField = true;
        }
        MethodNode mPlace = null, mClinit = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("place".equals(mn.name)) mPlace = mn;
            else if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) mClinit = mn;
            else if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) hasHelper = true;
        }
        if (mPlace == null) {
            System.err.println("MISSING_METHOD place");
            System.exit(2);
        }

        // Find: NEW BlockPos; DUP; ... ; INVOKESPECIAL BlockPos.<init>(III)V
        TypeInsnNode newNode = null;
        AbstractInsnNode dupNode = null;
        MethodInsnNode initNode = null;
        boolean callsHelper = false;

        for (AbstractInsnNode i = mPlace.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && OWNER.equals(mi.owner) && HELPER_NAME.equals(mi.name) && HELPER_DESC.equals(mi.desc)) {
                callsHelper = true;
                break;
            }
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && BLOCK_POS.equals(ti.desc)) {
                AbstractInsnNode d = ti.getNext();
                while (d != null && d.getOpcode() < 0) d = d.getNext();
                if (d != null && d.getOpcode() == Opcodes.DUP) {
                    // Look ahead up to 10 instructions for INVOKESPECIAL BlockPos.<init>(III)V
                    AbstractInsnNode scan = d.getNext();
                    int steps = 0;
                    while (scan != null && steps < 12) {
                        if (scan instanceof MethodInsnNode mi
                                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                                && BLOCK_POS.equals(mi.owner)
                                && "<init>".equals(mi.name)
                                && "(III)V".equals(mi.desc)) {
                            newNode = ti;
                            dupNode = d;
                            initNode = mi;
                            break;
                        }
                        if (scan.getOpcode() >= 0) steps++;
                        scan = scan.getNext();
                    }
                    if (initNode != null) break;
                }
            }
        }

        boolean alreadyPatched = hasField && hasHelper && callsHelper;
        if (!alreadyPatched && initNode == null) {
            System.err.println("PATTERN_NOT_FOUND new BlockPos(III)");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED BlockStripeFeature.place (ThreadLocal MutableBlockPos)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH BlockStripeFeature.place");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED BlockStripeFeature.place");
                System.exit(0);
            }
            if (!hasField) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, FIELD_NAME, "Ljava/lang/ThreadLocal;", null, null));
            }
            if (!hasHelper) {
                cn.methods.add(buildHelper());
            }
            if (mClinit == null) {
                mClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                mClinit.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                mClinit.instructions.add(new InsnNode(Opcodes.DUP));
                mClinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                mClinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "Ljava/lang/ThreadLocal;"));
                mClinit.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mClinit);
            } else {
                boolean sets = false;
                for (AbstractInsnNode i = mClinit.instructions.getFirst(); i != null; i = i.getNext()) {
                    if (i instanceof FieldInsnNode fi && OWNER.equals(fi.owner) && FIELD_NAME.equals(fi.name)) {
                        sets = true;
                        break;
                    }
                }
                if (!sets) {
                    InsnList init = new InsnList();
                    init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                    init.add(new InsnNode(Opcodes.DUP));
                    init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                    init.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "Ljava/lang/ThreadLocal;"));
                    mClinit.instructions.insert(init);
                }
            }

            if (initNode != null) {
                mPlace.instructions.remove(newNode);
                mPlace.instructions.remove(dupNode);
                mPlace.instructions.set(initNode, new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED BlockStripeFeature.place (ThreadLocal MutableBlockPos)");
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

    with tempfile.TemporaryDirectory(prefix="spel_bs_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchSpelunkeryBlockStripe.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSpelunkeryBlockStripe", mode, str(in_file)]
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
