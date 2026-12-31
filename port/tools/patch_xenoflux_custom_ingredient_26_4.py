#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TechPower-Suite-26.4.jar.

Fixes a client crash in XenoFlux when rendering or indexing recipes that contain
NeoForge `ICustomIngredient`s (which throw `IllegalStateException: Cannot retrieve
values from custom ingredient!` when `Ingredient.getValues()` is invoked on MC 26.4):
  1. `com/triptech/xenoflux/client/codex/CodexLiveRecipeWidget.fromIngredient`:
     Replaces `Ingredient.getValues()` + `HolderSet.iterator()` with
     `Ingredient.items()` + `Stream.iterator()`.
  2. `com/triptech/xenoflux/compat/jei/XenoJeiPlugin.firstItemId`:
     Replaces `Ingredient.getValues()` + `HolderSet.stream()` with
     `Ingredient.items()`.
  - Adds marker field `private static final boolean oalgo$xenoCustomIng26` on both classes.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Verifies with `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`, and
    zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`,
    strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_xenoflux_custom_ingredient_26_4.py --check <jar> [--asm-dir <dir>]
  python port/tools/patch_xenoflux_custom_ingredient_26_4.py --apply <jar> [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGETS = [
    ("codex", "com/triptech/xenoflux/client/codex/CodexLiveRecipeWidget.class"),
    ("jei", "com/triptech/xenoflux/compat/jei/XenoJeiPlugin.class"),
]
MARKER_FIELD = "oalgo$xenoCustomIng26"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchXenoCustomIng implements Opcodes {
    private static final String MARKER = "oalgo$xenoCustomIng26";
    private static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String STREAM = "java/util/stream/Stream";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static void verifyBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + " " + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String targetMethod = "codex".equals(kind) ? "fromIngredient" : "firstItemId";
        String targetDesc = "codex".equals(kind)
                ? "(Lnet/minecraft/world/item/crafting/Ingredient;Lnet/minecraft/util/context/ContextMap;)Lcom/triptech/xenoflux/client/codex/CodexLiveRecipeWidget$ItemSlotView;"
                : "(Lnet/minecraft/world/item/crafting/Ingredient;)Ljava/util/Optional;";

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (targetMethod.equals(m.name) && targetDesc.equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing " + targetMethod + targetDesc + " in " + cn.name);
        }

        boolean markerPresent = hasField(cn, MARKER);
        int oldHits = 0;
        int newHits = 0;
        List<MethodInsnNode> toPatch = new ArrayList<>();

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (ING.equals(mi.owner) && "getValues".equals(mi.name) && "()Lnet/minecraft/core/HolderSet;".equals(mi.desc)) {
                    oldHits++;
                    toPatch.add(mi);
                } else if (ING.equals(mi.owner) && "items".equals(mi.name) && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                    newHits++;
                }
            }
        }

        if (markerPresent && oldHits == 0 && newHits >= 1) {
            System.out.println("STATUS=OK");
            return;
        }
        if (oldHits == 0 && newHits == 0) {
            throw new IllegalStateException("Neither getValues() nor items() found in " + cn.name + "." + targetMethod);
        }
        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        for (MethodInsnNode mi : toPatch) {
            AbstractInsnNode nxt = nextReal(mi);
            if (!(nxt instanceof MethodInsnNode nextMi)) {
                throw new IllegalStateException("Expected MethodInsnNode after getValues() in " + cn.name);
            }
            mi.name = "items";
            mi.desc = "()Ljava/util/stream/Stream;";
            if ("codex".equals(kind)) {
                if (!HOLDER_SET.equals(nextMi.owner) || !"iterator".equals(nextMi.name) || !"()Ljava/util/Iterator;".equals(nextMi.desc)) {
                    throw new IllegalStateException("Unexpected follow-up call in CodexLiveRecipeWidget: " + nextMi.owner + "." + nextMi.name + nextMi.desc);
                }
                nextMi.setOpcode(INVOKEINTERFACE);
                nextMi.owner = STREAM;
                nextMi.name = "iterator";
                nextMi.desc = "()Ljava/util/Iterator;";
                nextMi.itf = true;
            } else {
                if (!HOLDER_SET.equals(nextMi.owner) || !"stream".equals(nextMi.name) || !"()Ljava/util/stream/Stream;".equals(nextMi.desc)) {
                    throw new IllegalStateException("Unexpected follow-up call in XenoJeiPlugin: " + nextMi.owner + "." + nextMi.name + nextMi.desc);
                }
                mn.instructions.remove(nextMi);
            }
        }

        if (!markerPresent) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_all(mode: str, jar_path: Path, asm_cp: str) -> tuple[bool, dict[str, bytes]]:
    javac, java = find_java_tools()
    replacements: dict[str, bytes] = {}
    all_ok = True
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        src = tmp / "PatchXenoCustomIng.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for kind, entry in TARGETS:
                if entry not in names:
                    raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                in_cls = tmp / f"{kind}_in.class"
                out_cls = tmp / f"{kind}_out.class"
                in_cls.write_bytes(zf.read(entry))
                run = subprocess.run(
                    [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchXenoCustomIng", kind, mode, str(in_cls), str(out_cls)],
                    capture_output=True,
                    text=True,
                )
                if run.returncode != 0:
                    raise RuntimeError(f"java failed for {kind}:\n{run.stdout}\n{run.stderr}")
                status = ""
                for line in run.stdout.splitlines():
                    if line.startswith("STATUS="):
                        status = line.split("=", 1)[1].strip()
                if status == "PENDING":
                    all_ok = False
                elif status == "PATCHED":
                    all_ok = False
                    replacements[entry] = out_cls.read_bytes()
                elif status != "OK":
                    raise RuntimeError(f"Unexpected status '{status}' for {kind}")
    return all_ok, replacements


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR", help="Check whether patch is applied (0=OK, 1=PENDING)")
    group.add_argument("--apply", metavar="JAR", help="Apply patch idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    args = parser.parse_args()

    jar_path = Path(args.check or args.apply)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        mode = "--check" if args.check else "--apply"
        all_ok, replacements = run_all(mode, jar_path, asm_cp)
        if args.check:
            print("CHECK=OK" if all_ok else "CHECK=PENDING")
            return 0 if all_ok else 1
        if replacements:
            rewrite_jar(jar_path, replacements)
            print(f"APPLIED {len(replacements)} classes to {jar_path.name}")
        else:
            print(f"ALREADY_APPLIED {jar_path.name}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
