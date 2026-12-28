#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar.

Fixes server & client NullPointerException (which disconnects players with
"Network Protocol Error" inside ServerboundUseItemOnPacket) when performing
Create manual item application (e.g. Andesite Alloy on stripped log) or
inserting fuel into a Blaze Burner with an item that has no crafting remainder:
  java.lang.NullPointerException: Cannot invoke
    "net.minecraft.world.item.ItemStackTemplate.create()" because the return
    value of "net.minecraft.world.item.ItemStack.getCraftingRemainder()" is null
    at com.simibubi.create.content.kinetics.deployer.ManualApplicationRecipe.manualApplicationRecipesApplyInWorld(ManualApplicationRecipe.java:97)

Root cause:
  In MC 26.4, `ItemStack.getCraftingRemainder()` returns `@Nullable ItemStackTemplate`
  (`null` when the item has no crafting remainder). Two Create call sites invoke
  `ItemStack.getCraftingRemainder().create()` directly without a null check:
    1. `com/simibubi/create/content/kinetics/deployer/ManualApplicationRecipe.class`
    2. `com/simibubi/create/content/processing/burner/BlazeBurnerBlock.class`

Fix:
  Replace each unguarded 2-instruction sequence:
    INVOKEVIRTUAL net/minecraft/world/item/ItemStack.getCraftingRemainder ()Lnet/minecraft/world/item/ItemStackTemplate;
    INVOKEVIRTUAL net/minecraft/world/item/ItemStackTemplate.create ()Lnet/minecraft/world/item/ItemStack;
  with Create's own null-safe static helper:
    INVOKESTATIC com/simibubi/create/foundation/item/ItemHelper.getCraftingRemainder (Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Create-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "com/simibubi/create/content/kinetics/deployer/ManualApplicationRecipe.class",
    "com/simibubi/create/content/processing/burner/BlazeBurnerBlock.class",
)

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchCreateCraftingRemainder {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_TEMPLATE = "net/minecraft/world/item/ItemStackTemplate";
    private static final String ITEM_HELPER = "com/simibubi/create/foundation/item/ItemHelper";
    private static final String GET_REMAINDER_NAME = "getCraftingRemainder";
    private static final String GET_REMAINDER_DESC = "()Lnet/minecraft/world/item/ItemStackTemplate;";
    private static final String CREATE_NAME = "create";
    private static final String CREATE_DESC = "()Lnet/minecraft/world/item/ItemStack;";
    private static final String SAFE_REMAINDER_DESC =
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println(
                    "Usage: PatchCreateCraftingRemainder <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int[] counts = inspectClass(cn);
        int unpatched = counts[0];
        int patched = counts[1];
        if (unpatched == 0 && patched == 0) {
            System.err.println("ERROR: no getCraftingRemainder target site found in " + cn.name);
            System.exit(2);
        }

        boolean alreadyPatched = (unpatched == 0 && patched >= 1);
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
            outBytes = patchClass(cn);
            verifyBytecode(outBytes);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode node) {
        while (node != null && node.getOpcode() == -1) {
            node = node.getNext();
        }
        return node;
    }

    private static boolean isUnguardedRemainder(AbstractInsnNode n0, AbstractInsnNode n1) {
        return n0 instanceof MethodInsnNode m0
                && m0.getOpcode() == Opcodes.INVOKEVIRTUAL
                && ITEM_STACK.equals(m0.owner)
                && GET_REMAINDER_NAME.equals(m0.name)
                && GET_REMAINDER_DESC.equals(m0.desc)
                && n1 instanceof MethodInsnNode m1
                && m1.getOpcode() == Opcodes.INVOKEVIRTUAL
                && ITEM_STACK_TEMPLATE.equals(m1.owner)
                && CREATE_NAME.equals(m1.name)
                && CREATE_DESC.equals(m1.desc);
    }

    private static boolean isSafeRemainder(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKESTATIC
                && ITEM_HELPER.equals(m.owner)
                && GET_REMAINDER_NAME.equals(m.name)
                && SAFE_REMAINDER_DESC.equals(m.desc);
    }

    private static int[] inspectClass(ClassNode cn) {
        int unpatched = 0;
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                if (cur.getOpcode() == -1) {
                    continue;
                }
                AbstractInsnNode nxt = nextReal(cur.getNext());
                if (isUnguardedRemainder(cur, nxt)) {
                    unpatched++;
                } else if (isSafeRemainder(cur)) {
                    patched++;
                }
            }
        }
        return new int[] { unpatched, patched };
    }

    private static byte[] patchClass(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; ) {
                AbstractInsnNode next = cur.getNext();
                if (cur.getOpcode() != -1) {
                    AbstractInsnNode nxtReal = nextReal(cur.getNext());
                    if (isUnguardedRemainder(cur, nxtReal)) {
                        MethodInsnNode safeCall = new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                ITEM_HELPER,
                                GET_REMAINDER_NAME,
                                SAFE_REMAINDER_DESC,
                                false);
                        mn.instructions.insertBefore(cur, safeCall);
                        next = nxtReal.getNext();
                        mn.instructions.remove(cur);
                        mn.instructions.remove(nxtReal);
                        replaced++;
                    }
                }
                cur = next;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("Expected to replace at least one site in " + cn.name);
        }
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
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
        int[] counts = inspectClass(cn);
        if (counts[0] != 0 || counts[1] < 1) {
            throw new IllegalStateException(
                    "Post-patch verification failed: unpatched=" + counts[0] + " patched=" + counts[1]);
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchCreateCraftingRemainder.java"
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
    if out_file.exists():
        out_file.unlink()
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchCreateCraftingRemainder", mode, str(in_file), str(out_file)],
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
        names = set(zf.namelist())
        for cls in TARGET_CLASSES:
            if cls not in names:
                print(f"MISSING_CLASS: {cls} in {jar_path}", file=sys.stderr)
                return 2
        raw_map = {cls: zf.read(cls) for cls in TARGET_CLASSES}

    any_unpatched = False
    with tempfile.TemporaryDirectory(prefix="create_rem_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        for cls in TARGET_CLASSES:
            rc, _, msg = run_class_op("check", raw_map[cls], tmp, java, asm_cp)
            print(f"{jar_path.name} [{cls}]: {msg}")
            if rc == 2:
                return 2
            if rc == 1:
                any_unpatched = True
    return 1 if any_unpatched else 0


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_rem_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for cls in TARGET_CLASSES:
                if cls not in names:
                    print(f"MISSING_CLASS: {cls} in {jar_path}", file=sys.stderr)
                    return 2

            updates: dict[str, bytes] = {}
            for cls in TARGET_CLASSES:
                rc, patched_bytes, msg = run_class_op("apply", zin.read(cls), tmp, java, asm_cp)
                if rc != 0:
                    print(f"ERROR patching {cls}: {msg}", file=sys.stderr)
                    return rc
                if msg != "ALREADY_PATCHED":
                    updates[cls] = patched_bytes

            if not updates:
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
                    data = updates[name] if name in updates else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: PATCHED_OK ({len(updates)} classes) sha256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"SELF_TEST FAIL: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="create_rem_st_") as td:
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
