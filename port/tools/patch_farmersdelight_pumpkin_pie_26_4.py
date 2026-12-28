#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FarmersDelight-Suite-26.4.jar.

Fixes fatal client & server StackOverflowError when right-clicking a block with
a Pumpkin Pie (`minecraft:pumpkin_pie`) on a surface where the pie block cannot
be placed:
  java.lang.StackOverflowError
    at net.minecraft.world.item.BlockItem.useOn(BlockItem.java:49)
    at net.minecraft.world.item.Item.handler$...$farmersdelight$usePumpkinPie(Item.java:...)
    at net.minecraft.world.item.Item.useOn(Item.java:206)
    at net.minecraft.world.item.BlockItem.useOn(BlockItem.java:49)

Root cause in `vectorwing/farmersdelight/common/mixin/PlacePumpkinPieMixin.usePumpkinPie`:
  The `@Inject(method = "useOn", at = @At("HEAD"), cancellable = true)` mixin on
  `net.minecraft.world.item.Item` delegates to `ModItems.DEBUG_PUMPKIN_PIE.get().useOn(context)`
  whenever `context.getItemInHand().is(Items.PUMPKIN_PIE)`.
  `DEBUG_PUMPKIN_PIE` is a `BlockItem`. When `BlockItem.place(...)` fails,
  `BlockItem.useOn` falls back to `super.useOn(context)` (`Item.useOn`), which
  re-enters `PlacePumpkinPieMixin.usePumpkinPie` with the same `context`
  (still holding `Items.PUMPKIN_PIE`) and recurses infinitely.

Fix:
  Prepend an identity guard at the entry of `PlacePumpkinPieMixin.usePumpkinPie`:
    if ((Object) this != Items.PUMPKIN_PIE) return;
  In bytecode (`ALOAD 0`, `GETSTATIC Items.PUMPKIN_PIE`, `IF_ACMPEQ continueLabel`,
  `RETURN`, `continueLabel`, `FrameNode(F_NEW, ...)`).
  - First call (`Items.PUMPKIN_PIE.useOn`): `this == Items.PUMPKIN_PIE` -> proceeds normally.
  - Fallback call (`DEBUG_PUMPKIN_PIE` -> `BlockItem.useOn` -> `super.useOn`):
    `this == DEBUG_PUMPKIN_PIE != Items.PUMPKIN_PIE` -> returns immediately.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
nested JAR `ZIP_STORED` preservation, and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\FarmersDelight-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASS = "vectorwing/farmersdelight/common/mixin/PlacePumpkinPieMixin.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchFarmersDelightPumpkinPie {
    private static final String TARGET_METHOD = "usePumpkinPie";
    private static final String TARGET_DESC =
            "(Lnet/minecraft/world/item/context/UseOnContext;"
                    + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
    private static final String ITEMS_OWNER = "net/minecraft/world/item/Items";
    private static final String PUMPKIN_PIE_FIELD = "PUMPKIN_PIE";
    private static final String ITEM_DESC = "Lnet/minecraft/world/item/Item;";
    private static final String USE_ON_CTX_OWNER = "net/minecraft/world/item/context/UseOnContext";
    private static final String ITEM_STACK_OWNER = "net/minecraft/world/item/ItemStack";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println(
                    "Usage: PatchFarmersDelightPumpkinPie <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = findTargetMethod(cn);
        if (target == null) {
            System.err.println("ERROR: method not found: " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        int state = inspectState(target);
        if (state == -1) {
            System.err.println("ERROR: unexpected bytecode head in " + TARGET_METHOD);
            System.exit(2);
        }

        boolean alreadyPatched = (state == 1);
        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] outBytes;
        if (alreadyPatched) {
            outBytes = raw;
            System.out.println("ALREADY_PATCHED");
        } else {
            outBytes = patchClass(cn, target);
            verifyBytecode(outBytes);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    private static MethodNode findTargetMethod(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode node) {
        while (node != null && node.getOpcode() == -1) {
            node = node.getNext();
        }
        return node;
    }

    /** Returns 1 if patched, 0 if unpatched (expected upstream head), -1 if unrecognized. */
    private static int inspectState(MethodNode mn) {
        AbstractInsnNode n0 = nextReal(mn.instructions.getFirst());
        if (n0 == null) {
            return -1;
        }
        AbstractInsnNode n1 = nextReal(n0.getNext());
        AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
        AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());

        if (n0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && n1 instanceof FieldInsnNode f1
                && f1.getOpcode() == Opcodes.GETSTATIC
                && ITEMS_OWNER.equals(f1.owner)
                && PUMPKIN_PIE_FIELD.equals(f1.name)
                && ITEM_DESC.equals(f1.desc)
                && n2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IF_ACMPEQ
                && n3 instanceof InsnNode i3 && i3.getOpcode() == Opcodes.RETURN) {
            return 1;
        }

        if (n0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 1
                && n1 instanceof MethodInsnNode m1
                && m1.getOpcode() == Opcodes.INVOKEVIRTUAL
                && USE_ON_CTX_OWNER.equals(m1.owner)
                && "getItemInHand".equals(m1.name)
                && n2 instanceof FieldInsnNode f2
                && f2.getOpcode() == Opcodes.GETSTATIC
                && ITEMS_OWNER.equals(f2.owner)
                && PUMPKIN_PIE_FIELD.equals(f2.name)
                && ITEM_DESC.equals(f2.desc)
                && n3 instanceof MethodInsnNode m3
                && m3.getOpcode() == Opcodes.INVOKEVIRTUAL
                && ITEM_STACK_OWNER.equals(m3.owner)
                && "is".equals(m3.name)) {
            return 0;
        }
        return -1;
    }

    private static byte[] patchClass(ClassNode cn, MethodNode target) {
        AbstractInsnNode firstReal = nextReal(target.instructions.getFirst());
        if (firstReal == null) {
            throw new IllegalStateException("Empty method body in " + TARGET_METHOD);
        }

        LabelNode continueLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(
                Opcodes.GETSTATIC, ITEMS_OWNER, PUMPKIN_PIE_FIELD, ITEM_DESC));
        guard.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, continueLabel));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(continueLabel);
        guard.add(new FrameNode(
                Opcodes.F_NEW,
                3,
                new Object[] {
                    cn.name,
                    USE_ON_CTX_OWNER,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
                },
                0,
                new Object[0]));

        target.instructions.insertBefore(firstReal, guard);
        target.maxStack = Math.max(target.maxStack, 2);

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        boolean verifiedTarget = false;
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                if (inspectState(mn) != 1) {
                    throw new IllegalStateException("Post-patch guard check failed");
                }
                verifiedTarget = true;
            }
        }
        if (!verifiedTarget) {
            throw new IllegalStateException("Target method missing after patch");
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchFarmersDelightPumpkinPie.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [str(javac), "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp


def run_class_op(
    mode: str,
    class_bytes: bytes,
    tmp: Path,
    java: Path,
    asm_cp: str,
) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchFarmersDelightPumpkinPie", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    out_bytes = out_file.read_bytes() if out_file.exists() else b""
    return res.returncode, out_bytes, (res.stdout + res.stderr).strip()


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="fd_pie_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        rc, _, msg = run_class_op("check", raw, tmp, java, asm_cp)
        print(f"{jar_path.name}: {msg}")
        return rc


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="fd_pie_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_CLASS not in zin.namelist():
                print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
                return 2
            raw = zin.read(TARGET_CLASS)
            rc, patched_bytes, msg = run_class_op("apply", raw, tmp, java, asm_cp)
            if rc != 0:
                print(f"ERROR patching {jar_path.name}: {msg}", file=sys.stderr)
                return rc
            if msg == "ALREADY_PATCHED":
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0

            out_jar = tmp / jar_path.name
            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = (
                        zipfile.ZIP_STORED
                        if (name.endswith("/") or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED)
                        else zipfile.ZIP_DEFLATED
                    )
                    new_info.external_attr = info.external_attr
                    data = patched_bytes if name == TARGET_CLASS else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"SELF_TEST FAIL: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="fd_pie_st_") as td:
        td_path = Path(td)
        c1 = td_path / "copy1.jar"
        c2 = td_path / "copy2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        if apply_jar(c1) != 0:
            print("SELF_TEST FAIL: first apply failed", file=sys.stderr)
            return 2
        h1 = sha256_file(c1)
        if check_jar(c1) != 0:
            print("SELF_TEST FAIL: post-apply check failed", file=sys.stderr)
            return 2
        if apply_jar(c1) != 0 or sha256_file(c1) != h1:
            print("SELF_TEST FAIL: IDEM mismatch", file=sys.stderr)
            return 2
        if apply_jar(c2) != 0 or sha256_file(c2) != h1:
            print("SELF_TEST FAIL: DET mismatch", file=sys.stderr)
            return 2

        bad_jij = 0
        with zipfile.ZipFile(c1, "r") as znew:
            tz = znew.testzip()
            if tz is not None:
                print(f"SELF_TEST FAIL: testzip={tz}", file=sys.stderr)
                return 2
            for info in znew.infolist():
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
        if bad_jij != 0:
            print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
            return 2

        neg = td_path / "neg.jar"
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        if check_jar(neg) != 2:
            print("SELF_TEST FAIL: NEG expected rc=2", file=sys.stderr)
            return 2

        print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None BAD_JIJ=0 sha256={h1[:16]}")
        return 0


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
    return check_jar(args.jar) if args.check else apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
