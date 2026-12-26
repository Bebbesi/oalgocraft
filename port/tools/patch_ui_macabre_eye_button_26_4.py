#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for macabre-26.4.jar UI overlaps.

Fixes `com/curseforge/macabrefix/eye/client/MacabreEyeClientForge.onInventoryInit`:
  - `InventoryScreen`: moves hardcoded `EyeButton` from `(leftPos + 152, topPos + 62)`
    (which overlaps Quark `InventorySorting` at `(158, 71)` and IPN `SORT_COLUMNS`/`SORT_ROWS`
    at `(147..169, 71..81)`) to `(leftPos + 77, topPos + 44)` (16x16 directly above the
    offhand slot `(77, 62)` — 2 px clear of player portrait `x<=75`, 5 px clear of 2x2 grid
    `x>=98`, 2 px clear of offhand `y>=62`).
  - `CreativeModeInventoryScreen`: aligns initial `EyeButton` coordinates from
    `(leftPos + 152, topPos + 62)` (which overlaps Survival-tab slots `(153, 54)` and
    `(153, 72)` on frame 0 before `extractContents` runs) to `(leftPos + 134, topPos + 20)`,
    matching what `EyeButton.extractContents` already enforces every frame (symmetric across
    from offhand `(35, 20)` and clear of all slots, portrait, Curios, and Aether buttons).

Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no `COMPUTE_FRAMES`), so stack map
frames, line numbers, and local variable tables stay exact without changing stack depth.

Usage:
  python port/tools/patch_ui_macabre_eye_button_26_4.py --check <jar>
  python port/tools/patch_ui_macabre_eye_button_26_4.py --apply <jar>
  python port/tools/patch_ui_macabre_eye_button_26_4.py --self-test <jar>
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

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FORGE_CLS = "com/curseforge/macabrefix/eye/client/MacabreEyeClientForge.class"
EYE_BTN_CLS = "com/curseforge/macabrefix/eye/client/MacabreEyeClientForge$EyeButton.class"
TARGETS = (FORGE_CLS, EYE_BTN_CLS)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchUiMacabreEyeButton {
    static final String INV_OWNER = "net/minecraft/client/gui/screens/inventory/InventoryScreen";
    static final String CRE_OWNER = "net/minecraft/client/gui/screens/inventory/CreativeModeInventoryScreen";
    static final String INIT_NAME = "onInventoryInit";
    static final String INIT_DESC = "(Lnet/neoforged/neoforge/client/event/ScreenEvent$Init$Post;)V";
    static final String EXTRACT_NAME = "extractContents";
    static final String EXTRACT_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";

    static final int OLD_X = 152;
    static final int OLD_Y = 62;
    static final int INV_NEW_X = 77;
    static final int INV_NEW_Y = 44;
    static final int CRE_NEW_X = 134;
    static final int CRE_NEW_Y = 20;

    static int readIntConst(AbstractInsnNode insn) {
        if (insn == null) return Integer.MIN_VALUE;
        int op = insn.getOpcode();
        if (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH) {
            return ((IntInsnNode) insn).operand;
        }
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) {
            return op - Opcodes.ICONST_0;
        }
        if (op == Opcodes.LDC) {
            Object cst = ((LdcInsnNode) insn).cst;
            if (cst instanceof Integer i) return i;
        }
        throw new IllegalStateException("Expected integer constant instruction, got opcode=" + op + " " + insn.getClass().getSimpleName());
    }

    static AbstractInsnNode makeIntConst(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(Opcodes.BIPUSH, v);
        if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) return new IntInsnNode(Opcodes.SIPUSH, v);
        return new LdcInsnNode(v);
    }

    static boolean isGetMethod(AbstractInsnNode insn, String owner, String name) {
        return insn instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && m.owner.equals(owner)
            && m.name.equals(name)
            && m.desc.equals("()I");
    }

    static boolean isSetMethod(AbstractInsnNode insn, String name) {
        return insn instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && m.name.equals(name)
            && m.desc.equals("(I)V");
    }

    static int patchBranch(MethodNode mn, String owner, String label, int newX, int newY, boolean checkOnly) {
        int matches = 0;
        int changed = 0;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i <= arr.length - 7; i++) {
            if (!isGetMethod(arr[i], owner, "getLeftPos")) continue;
            AbstractInsnNode xInsn = arr[i + 1];
            if (arr[i + 2].getOpcode() != Opcodes.IADD) continue;
            if (!isGetMethod(arr[i + 4], owner, "getTopPos")) continue;
            AbstractInsnNode yInsn = arr[i + 5];
            if (arr[i + 6].getOpcode() != Opcodes.IADD) continue;

            matches++;
            int curX = readIntConst(xInsn);
            int curY = readIntConst(yInsn);
            if (curX == newX && curY == newY) {
                continue;
            }
            if (curX != OLD_X || curY != OLD_Y) {
                throw new IllegalStateException(label + ": unexpected EyeButton offset (" + curX + ", " + curY + "), expected (" + OLD_X + ", " + OLD_Y + ") or (" + newX + ", " + newY + ")");
            }
            if (!checkOnly) {
                mn.instructions.set(xInsn, makeIntConst(newX));
                mn.instructions.set(yInsn, makeIntConst(newY));
            }
            changed++;
        }
        if (matches != 1) {
            throw new IllegalStateException(label + ": expected exactly 1 EyeButton coordinate sequence, found " + matches);
        }
        return changed;
    }

    static void verifyEyeButtonExtract(byte[] btnBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(btnBytes).accept(cn, ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(EXTRACT_NAME) && m.desc.equals(EXTRACT_DESC)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("EyeButton.extractContents not found");
        }
        int xMatches = 0, yMatches = 0;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i <= arr.length - 4; i++) {
            if (arr[i + 2].getOpcode() != Opcodes.IADD) continue;
            if (isGetMethod(arr[i], CRE_OWNER, "getLeftPos") && isSetMethod(arr[i + 3], "setX")) {
                int x = readIntConst(arr[i + 1]);
                if (x != CRE_NEW_X) {
                    throw new IllegalStateException("EyeButton.extractContents sets Creative X=" + x + ", expected " + CRE_NEW_X);
                }
                xMatches++;
            } else if (isGetMethod(arr[i], CRE_OWNER, "getTopPos") && isSetMethod(arr[i + 3], "setY")) {
                int y = readIntConst(arr[i + 1]);
                if (y != CRE_NEW_Y) {
                    throw new IllegalStateException("EyeButton.extractContents sets Creative Y=" + y + ", expected " + CRE_NEW_Y);
                }
                yMatches++;
            }
        }
        if (xMatches != 1 || yMatches != 1) {
            throw new IllegalStateException("EyeButton.extractContents: expected 1 Creative setX/setY pair, found x=" + xMatches + " y=" + yMatches);
        }
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path forgeIn = Path.of(args[1]);
        Path btnIn = Path.of(args[2]);
        Path forgeOut = Path.of(args[3]);

        verifyEyeButtonExtract(Files.readAllBytes(btnIn));

        byte[] orig = Files.readAllBytes(forgeIn);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(INIT_NAME) && m.desc.equals(INIT_DESC)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("MacabreEyeClientForge.onInventoryInit not found");
        }

        int invChanged = patchBranch(mn, INV_OWNER, "InventoryScreen", INV_NEW_X, INV_NEW_Y, checkOnly);
        int creChanged = patchBranch(mn, CRE_OWNER, "CreativeModeInventoryScreen", CRE_NEW_X, CRE_NEW_Y, checkOnly);
        int total = invChanged + creChanged;

        if (checkOnly) {
            if (total == 0) {
                System.out.println("PATCHED: MacabreEyeClientForge.onInventoryInit (inv=77,44 cre=134,20; extractContents=134,20)");
                System.exit(0);
            }
            System.out.println("UNPATCHED: MacabreEyeClientForge.onInventoryInit pending=" + total + " (inv=" + invChanged + " cre=" + creChanged + ")");
            System.exit(1);
        }

        if (total == 0) {
            System.out.println("ALREADY_PATCHED: MacabreEyeClientForge.onInventoryInit (no changes)");
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        Files.write(forgeOut, patched);
        System.out.println("APPLIED: MacabreEyeClientForge.onInventoryInit updated=" + total + " (inv=" + invChanged + " cre=" + creChanged + ") size=" + orig.length + "->" + patched.length);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, str, dict[str, bytes]]:
    if not jar_path.is_file():
        return 2, f"MISSING_JAR: {jar_path}", {}
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        missing = [t for t in TARGETS if t not in names]
        if missing:
            return 2, f"MISSING_CLASSES: {jar_path.name} -> {missing}", {}
        forge_bytes = z.read(FORGE_CLS)
        btn_bytes = z.read(EYE_BTN_CLS)

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="ui_mac_eye_") as td:
        work = Path(td)
        src = work / "PatchUiMacabreEyeButton.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}")

        forge_in = work / "forge_in.class"
        btn_in = work / "btn_in.class"
        forge_out = work / "forge_out.class"
        forge_in.write_bytes(forge_bytes)
        btn_in.write_bytes(btn_bytes)

        mode = "--check" if check_only else "--apply"
        r = subprocess.run(
            [java, "-cp", f"{work}{os.pathsep}{cp}", "PatchUiMacabreEyeButton", mode, str(forge_in), str(btn_in), str(forge_out)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        updates: dict[str, bytes] = {}
        if not check_only and r.returncode == 0 and forge_out.is_file():
            updates[FORGE_CLS] = forge_out.read_bytes()
        return r.returncode, r.stdout.strip(), updates


def apply_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".uitmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = updates.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()


def check_jar(jar_path: Path) -> int:
    rc, out, _ = run_asm(jar_path, check_only=True)
    print(out)
    return rc


def apply_jar(jar_path: Path) -> int:
    rc, out, updates = run_asm(jar_path, check_only=False)
    if rc != 0:
        print(out, file=sys.stderr)
        return rc
    print(out)
    if updates:
        apply_updates(jar_path, updates)
        verify_zip_integrity(jar_path)
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ui_mac_eye_st_") as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        rc_pre = check_jar(c1)
        rc1 = apply_jar(c1)
        if rc1 != 0:
            raise AssertionError(f"apply1 failed rc={rc1}")
        h1 = sha256_file(c1)

        rc_post = check_jar(c1)
        if rc_post != 0:
            raise AssertionError(f"post-check failed rc={rc_post}")

        rc2 = apply_jar(c1)
        if rc2 != 0:
            raise AssertionError(f"apply2 failed rc={rc2}")
        h1_idem = sha256_file(c1)

        rc3 = apply_jar(c2)
        if rc3 != 0:
            raise AssertionError(f"det apply failed rc={rc3}")
        h2 = sha256_file(c2)

        # Verify unpatched class detection when input was unpatched.
        neg_ok = True
        if rc_pre != 0:
            neg_rc = check_jar(jar_path)
            neg_ok = neg_rc != 0

        with zipfile.ZipFile(c1, "r") as z:
            dups = len(z.namelist()) - len(set(z.namelist()))
            tz = z.testzip()

        idem = h1 == h1_idem
        det = h1 == h2
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} sha={h1[:16]}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar_pos", nargs="?", type=Path, help="Path to macabre-26.4.jar")
    ap.add_argument("--jar", dest="jar_opt", type=Path, help="Path to macabre-26.4.jar")
    args = ap.parse_args()
    jar = args.jar_opt or args.jar_pos
    if jar is None:
        ap.error("Provide the path to macabre-26.4.jar as a positional argument or via --jar.")
    if args.check:
        return check_jar(jar)
    if args.apply:
        return apply_jar(jar)
    return self_test(jar)


if __name__ == "__main__":
    raise SystemExit(main())
