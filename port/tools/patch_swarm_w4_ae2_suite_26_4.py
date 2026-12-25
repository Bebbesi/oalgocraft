#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave 4 audit patcher for AE2-Suite-26.4.jar.

Fixes 3 proven bugs missed in Wave 3:
1. es/degrassi/appex/block/entity/ExperienceConverterEntity.insertToItem(ItemStack):
   When converting glass bottles -> experience bottles with XP_CONVERTER_TICK_AMOUNT > 1,
   insertToItem simulated addItems(Items.EXPERIENCE_BOTTLE.getDefaultInstance(), true)
   (count 1) instead of copyWithCount(toRemove.count()), then removed all toRemove.count()
   glass bottles, committed the XP withdrawal, and discarded any uninserted remainder
   from the real addItems(..., false). Match extractFromItem by simulating the full count.
2. assets/arseng/models/block/source_drive_cell.json:
   Fix broken parent "ae2:block/drive/drive_cell" -> "ae2:block/drive_cell" (slot "cell"
   matches identically).
3. assets/ae2lt/models/block/advanced_firmament_conversion_core.json:
   Referenced by blockstates/firmament_conversion_core.json for advanced=true states;
   overrides "top" to missing sprite "ae2lt:block/lightning_collapse_matrix" (only exists
   in textures/item/, not the blocks atlas). Point "top" to
   "ae2lt:block/firmament_conversion_core_flash", matching parent firmament_conversion_core.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, and
CheckClassAdapter verification; preserves ZIP_STORED on META-INF/jarjar/*.jar; atomic rewrite.
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tool, rewrite_jar_atomic, sha256_file

TARGET_CLASS = "es/degrassi/appex/block/entity/ExperienceConverterEntity.class"
ARSENG_MODEL = "assets/arseng/models/block/source_drive_cell.json"
AE2LT_MODEL = "assets/ae2lt/models/block/advanced_firmament_conversion_core.json"

OLD_ARSENG_PARENT = "ae2:block/drive/drive_cell"
NEW_ARSENG_PARENT = "ae2:block/drive_cell"

OLD_AE2LT_TOP = "ae2lt:block/lightning_collapse_matrix"
NEW_AE2LT_TOP = "ae2lt:block/firmament_conversion_core_flash"

JAVA_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchW4Ae2Suite {
    private static final String TARGET_INTERNAL = "es/degrassi/appex/block/entity/ExperienceConverterEntity";
    private static final String TARGET_METHOD = "insertToItem";
    private static final String TARGET_DESC = "(Lnet/minecraft/world/item/ItemStack;)Z";

    private static final String INV_OWNER = "appeng/util/inv/CombinedInternalInventory";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEMS = "net/minecraft/world/item/Items";
    private static final String ADD_ITEMS_DESC = "(Lnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getNext();
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
                continue;
            }
            return n;
        }
        return null;
    }

    private static byte[] readEntry(ZipFile zf, String name) throws Exception {
        ZipEntry e = zf.getEntry(name);
        if (e == null) {
            throw new IllegalStateException("Missing entry: " + name);
        }
        try (InputStream is = zf.getInputStream(e);
             ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            is.transferTo(bos);
            return bos.toByteArray();
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
            && fi.getOpcode() == op
            && owner.equals(fi.owner)
            && name.equals(fi.name)
            && desc.equals(fi.desc);
    }

    private static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc, boolean itf) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == op
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc)
            && mi.itf == itf;
    }

    private static boolean isVar(AbstractInsnNode n, int op, int idx) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == op && vi.var == idx;
    }

    private static void verifyBytecode(byte[] data) throws Exception {
        ClassNode checked = new ClassNode();
        new ClassReader(data).accept(new CheckClassAdapter(checked, true), 0);
        Analyzer<?> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : checked.methods) {
            analyzer.analyze(checked.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outClass = args.length >= 3 ? Path.of(args[2]) : null;

        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            raw = readEntry(zf, TARGET_INTERNAL + ".class");
        }

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = requireMethod(cn, TARGET_METHOD, TARGET_DESC);

        int oldHits = 0;
        int newHits = 0;
        AbstractInsnNode insertAfter = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isField(n, Opcodes.GETFIELD, TARGET_INTERNAL, "internalInventory", "L" + INV_OWNER + ";")) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(n);
            AbstractInsnNode n2 = nextReal(n1);
            if (!isField(n1, Opcodes.GETSTATIC, ITEMS, "EXPERIENCE_BOTTLE", "L" + ITEM + ";")) {
                continue;
            }
            if (!isMethod(n2, Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false)) {
                continue;
            }
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            if (n3 != null && n3.getOpcode() == Opcodes.ICONST_1
                && isMethod(n4, Opcodes.INVOKEVIRTUAL, INV_OWNER, "addItems", ADD_ITEMS_DESC, false)) {
                oldHits++;
                insertAfter = n2;
            } else if (isVar(n3, Opcodes.ALOAD, 10)) {
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                if (isMethod(n4, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "count", "()I", false)
                    && isMethod(n5, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false)
                    && n6 != null && n6.getOpcode() == Opcodes.ICONST_1
                    && isMethod(n7, Opcodes.INVOKEVIRTUAL, INV_OWNER, "addItems", ADD_ITEMS_DESC, false)) {
                    newHits++;
                }
            }
        }

        if (oldHits + newHits != 1) {
            throw new IllegalStateException(
                "Unexpected insertToItem simulate addItems matches: old=" + oldHits + " new=" + newHits
            );
        }

        if ("check".equals(mode)) {
            if (oldHits == 0 && newHits == 1) {
                System.out.println("CHECK_OK class_patched");
                return;
            }
            System.out.println("CHECK_NEEDS_PATCH class_unpatched old=" + oldHits + " new=" + newHits);
            System.exit(2);
        }

        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        if (oldHits == 1) {
            mn.instructions.insert(
                insertAfter,
                new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false)
            );
            mn.instructions.insert(
                insertAfter,
                new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "count", "()I", false)
            );
            mn.instructions.insert(insertAfter, new VarInsnNode(Opcodes.ALOAD, 10));

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] patched = cw.toByteArray();
            verifyBytecode(patched);
            if (outClass != null) {
                Files.write(outClass, patched);
            }
            System.out.println("APPLY_PATCHED");
        } else {
            verifyBytecode(raw);
            System.out.println("APPLY_ALREADY_PATCHED");
        }
    }
}
"""


def _check_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:compress={info.compress_type}")
                with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nzf:
                    tz = nzf.testzip()
                    if tz is not None:
                        bad.append(f"{info.filename}:testzip={tz}")
    return bad


def _compile_helper(td: Path) -> tuple[str, str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = ";".join(find_asm_paths()) if sys.platform == "win32" else ":".join(find_asm_paths())
    src = td / "PatchW4Ae2Suite.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(td), str(src)], check=True)
    run_cp = f"{asm_cp};{td}" if sys.platform == "win32" else f"{asm_cp}:{td}"
    return java, run_cp, "PatchW4Ae2Suite"


def _patch_json_bytes(raw: bytes, entry_name: str, field_path: tuple[str, ...], old_val: str, new_val: str) -> tuple[str, bytes | None]:
    doc = json.loads(raw.decode("utf-8"))
    target = doc
    for key in field_path[:-1]:
        if not isinstance(target, dict) or key not in target:
            raise IllegalStateException(f"Missing path {field_path} in {entry_name}")
        target = target[key]
    leaf = field_path[-1]
    cur = target.get(leaf)
    if cur == new_val:
        return "patched", None
    if cur != old_val:
        raise IllegalStateException(f"Unexpected {entry_name} {field_path}={cur!r}, expected {old_val!r} or {new_val!r}")
    target[leaf] = new_val
    return "unpatched", (json.dumps(doc, indent=2) + "\n").encode("utf-8")


class IllegalStateException(RuntimeError):
    pass


def _inspect_jsons(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    unpatched: list[str] = []
    specs = (
        (ARSENG_MODEL, ("parent",), OLD_ARSENG_PARENT, NEW_ARSENG_PARENT),
        (AE2LT_MODEL, ("textures", "top"), OLD_AE2LT_TOP, NEW_AE2LT_TOP),
    )
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry, path, old_val, new_val in specs:
            if entry not in names:
                raise IllegalStateException(f"Missing entry: {entry}")
            state, new_bytes = _patch_json_bytes(zf.read(entry), entry, path, old_val, new_val)
            if state == "unpatched":
                unpatched.append(entry)
                assert new_bytes is not None
                replacements[entry] = new_bytes
    return replacements, unpatched


def _check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 2
    try:
        _, unpatched_jsons = _inspect_jsons(jar_path)
    except Exception as exc:
        print(f"CHECK_FAIL: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        java, run_cp, main_cls = _compile_helper(td)
        proc = subprocess.run(
            [java, "-cp", run_cp, main_cls, "check", str(jar_path)],
            capture_output=True,
            text=True,
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if proc.returncode == 0 and not unpatched_jsons:
            return 0
        if unpatched_jsons:
            print(f"CHECK_NEEDS_PATCH jsons={unpatched_jsons}")
        return 2


def _apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 1
    replacements, _ = _inspect_jsons(jar_path)
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        java, run_cp, main_cls = _compile_helper(td)
        out_class = td / "ExperienceConverterEntity.class"
        proc = subprocess.run(
            [java, "-cp", run_cp, main_cls, "apply", str(jar_path), str(out_class)],
            capture_output=True,
            text=True,
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if proc.returncode != 0:
            return proc.returncode
        if out_class.is_file():
            replacements[TARGET_CLASS] = out_class.read_bytes()

    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        print(f"WROTE {len(replacements)} entries to {jar_path.name}")
    else:
        print(f"NO_CHANGES {jar_path.name}")
    return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        work_a = td / "a.jar"
        work_b = td / "b.jar"
        shutil.copy2(jar_path, work_a)
        shutil.copy2(jar_path, work_b)

        rc_a1 = _apply_jar(work_a)
        if rc_a1 != 0:
            return rc_a1
        sha_a1 = sha256_file(work_a)

        rc_chk = _check_jar(work_a)
        rc_a2 = _apply_jar(work_a)
        sha_a2 = sha256_file(work_a)

        rc_b = _apply_jar(work_b)
        sha_b = sha256_file(work_b)

        neg = td / "neg.jar"
        with zipfile.ZipFile(work_a, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASS:
                    zout.writestr(info, zin.read(info.filename))
        rc_neg = _check_jar(neg)

        with zipfile.ZipFile(work_a, "r") as zf:
            names = zf.namelist()
            tz = zf.testzip()
            dups = len(names) - len(set(names))
        bad_jij = _check_jij(work_a)

        idem = rc_chk == 0 and rc_a2 == 0 and sha_a1 == sha_a2
        det = rc_b == 0 and sha_a1 == sha_b
        neg_ok = rc_neg == 2
        print(f"IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave 4 AE2-Suite-26.4.jar audit patcher")
    parser.add_argument("--jar", type=Path, required=True, help="Path to AE2-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Check whether already patched")
    parser.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and negative tests")
    args = parser.parse_args()

    if args.self_test:
        return _self_test(args.jar)
    if args.check:
        return _check_jar(args.jar)
    return _apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
