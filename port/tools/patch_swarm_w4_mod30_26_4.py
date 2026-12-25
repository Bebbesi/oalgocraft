#!/usr/bin/env python3
"""Wave 4 Slice 30 ASM + asset patcher (MC 26.4).

Deterministic and idempotent; uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES
and ClassWriter.COMPUTE_MAXS (explicit F_NEW frames preserved, zero frame
recomputation), preserves ZIP_STORED entries (incl. META-INF/jarjar/*.jar),
and strips stale signature files if present.

Fixes:
  1. CC-Suite-26.4.jar:
     - dan200/computercraft/shared/container/BasicContainer#clearContent()V:
       replace List.clear() with Collections.fill(getItems(), ItemStack.EMPTY)
       (prevents UnsupportedOperationException on fixed-size NonNullList.withSize
       in DiskDriveBlockEntity, PrinterBlockEntity, and TurtleBlockEntity).
     - de/srendi/advancedperipherals/common/blocks/base/PeripheralBlockEntity#clearContent()V:
       replace NonNullList.clear() with Collections.fill(this.items, ItemStack.EMPTY)
       (prevents UnsupportedOperationException on fixed-size NonNullList.withSize).
     - assets/advancedperipherals/patchouli_books/manual/en_us/entries/peripherals/colony_integrator.json:
       add page-level "flag": "mod:minecolonies" on the crafting page (BookEntry.build
       only checks BookPage.canAdd/flag before calling loadRecipe, fixing Patchouli WARN).
  2. eternalstarlight-26.4.jar:
     - cn/leolezury/eternalstarlight/common/block/entity/SimpleContainerBlockEntity#clearContent()V:
       replace NonNullList.clear() with Collections.fill(getItems(), ItemStack.EMPTY)
       (prevents UnsupportedOperationException on fixed-size NonNullList.withSize
       in DryingRackBlockEntity and StarfireBirdNestBlockEntity).
  3. productivebees-26.4-13.13.0.jar:
     - cy/jdkdigital/productivebees/container/BottlerContainer$1#set(II)V:
       insert RETURN after PUTFIELD fluidId:I so case 0 does not fall through
       into case 1 and overwrite client fluid amount/contents with fluidId.
     - cy/jdkdigital/productivebees/container/CentrifugeContainer$1#set(II)V:
       same case 0 fall-through fix.
     - cy/jdkdigital/productivebees/container/HoneyGeneratorContainer$2#set(II)V:
       same case 0 fall-through fix.
  4. mowziesmobs-26.4-1.8.2.jar:
     - assets/mowziesmobs/models/block/black_pink_grottol.json:
       mowziesmobs:blocks/black_pink_grottol_particle -> mowziesmobs:block/black_pink_grottol_particle
     - assets/mowziesmobs/models/block/diamond_grottol.json:
       mowziesmobs:blocks/diamond_grottol_particle -> mowziesmobs:block/diamond_grottol_particle
     - assets/mowziesmobs/models/item/sol_visage_frame.json:
       mowziesmobs:entity/umvuthi_2 -> mowziesmobs:item/sol_visage
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_CC = "CC-Suite-26.4.jar"
JAR_ES = "eternalstarlight-26.4.jar"
JAR_PB = "productivebees-26.4-13.13.0.jar"
JAR_MM = "mowziesmobs-26.4-1.8.2.jar"

JSON_REPLACEMENTS: dict[str, dict[str, list[tuple[str, str]]]] = {
    JAR_CC: {
        "assets/advancedperipherals/patchouli_books/manual/en_us/entries/peripherals/colony_integrator.json": [
            (
                '{\n      "type": "crafting",\n      "recipe": "advancedperipherals:colony_integrator"\n    }',
                '{\n      "type": "crafting",\n      "recipe": "advancedperipherals:colony_integrator",\n      "flag": "mod:minecolonies"\n    }',
            ),
        ],
    },
    JAR_MM: {
        "assets/mowziesmobs/models/block/black_pink_grottol.json": [
            (
                '"mowziesmobs:blocks/black_pink_grottol_particle"',
                '"mowziesmobs:block/black_pink_grottol_particle"',
            ),
        ],
        "assets/mowziesmobs/models/block/diamond_grottol.json": [
            (
                '"mowziesmobs:blocks/diamond_grottol_particle"',
                '"mowziesmobs:block/diamond_grottol_particle"',
            ),
        ],
        "assets/mowziesmobs/models/item/sol_visage_frame.json": [
            (
                '"mowziesmobs:entity/umvuthi_2"',
                '"mowziesmobs:item/sol_visage"',
            ),
        ],
    },
}

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class W4Mod30AsmPatcher implements Opcodes {
    private static int pending = 0;
    private static int already = 0;

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String jarKind = args[1]; // cc | es | pb
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        boolean apply = "apply".equals(mode);

        if ("cc".equals(jarKind)) {
            process(inDir, outDir, apply,
                "dan200/computercraft/shared/container/BasicContainer.class",
                W4Mod30AsmPatcher::patchBasicContainerClear);
            process(inDir, outDir, apply,
                "de/srendi/advancedperipherals/common/blocks/base/PeripheralBlockEntity.class",
                W4Mod30AsmPatcher::patchPeripheralBeClear);
        } else if ("es".equals(jarKind)) {
            process(inDir, outDir, apply,
                "cn/leolezury/eternalstarlight/common/block/entity/SimpleContainerBlockEntity.class",
                W4Mod30AsmPatcher::patchSimpleContainerBeClear);
        } else if ("pb".equals(jarKind)) {
            process(inDir, outDir, apply,
                "cy/jdkdigital/productivebees/container/BottlerContainer$1.class",
                W4Mod30AsmPatcher::patchContainerDataFallthrough);
            process(inDir, outDir, apply,
                "cy/jdkdigital/productivebees/container/CentrifugeContainer$1.class",
                W4Mod30AsmPatcher::patchContainerDataFallthrough);
            process(inDir, outDir, apply,
                "cy/jdkdigital/productivebees/container/HoneyGeneratorContainer$2.class",
                W4Mod30AsmPatcher::patchContainerDataFallthrough);
        } else {
            throw new IllegalArgumentException("Unknown jarKind: " + jarKind);
        }

        System.out.println("RESULT kind=" + jarKind + " pending=" + pending + " already=" + already);
    }

    @FunctionalInterface
    interface Patcher {
        boolean patch(ClassNode cn);
    }

    private static void process(Path inDir, Path outDir, boolean apply, String rel, Patcher p) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.exists(src)) {
            throw new FileNotFoundException("Missing entry: " + rel);
        }
        byte[] orig = Files.readAllBytes(src);
        ClassNode cn = new ClassNode();
        ClassReader cr = new ClassReader(orig);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = p.patch(cn);
        if (changed) {
            pending++;
            if (apply) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, cw.toByteArray());
            }
        } else {
            already++;
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "#" + name + desc);
    }

    private static boolean patchClearToCollectionsFill(
            ClassNode cn, String methodDesc, String listClearOwner, String listClearName) {
        MethodNode mn = findMethod(cn, "clearContent", methodDesc);
        boolean hasFill = false;
        MethodInsnNode clearInsn = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi) {
                if ("java/util/Collections".equals(mi.owner) && "fill".equals(mi.name)
                        && "(Ljava/util/List;Ljava/lang/Object;)V".equals(mi.desc)) {
                    hasFill = true;
                }
                if (listClearOwner.equals(mi.owner) && listClearName.equals(mi.name) && "()V".equals(mi.desc)) {
                    clearInsn = mi;
                }
            }
        }
        if (hasFill && clearInsn == null) return false;
        if (clearInsn == null) {
            throw new IllegalStateException("Unexpected clearContent bytecode in " + cn.name);
        }
        InsnList add = new InsnList();
        add.add(new FieldInsnNode(
            GETSTATIC,
            "net/minecraft/world/item/ItemStack",
            "EMPTY",
            "Lnet/minecraft/world/item/ItemStack;"));
        add.add(new MethodInsnNode(
            INVOKESTATIC,
            "java/util/Collections",
            "fill",
            "(Ljava/util/List;Ljava/lang/Object;)V",
            false));
        mn.instructions.insertBefore(clearInsn, add);
        mn.instructions.remove(clearInsn);
        return true;
    }

    private static boolean patchBasicContainerClear(ClassNode cn) {
        return patchClearToCollectionsFill(cn, "()V", "java/util/List", "clear");
    }

    private static boolean patchPeripheralBeClear(ClassNode cn) {
        return patchClearToCollectionsFill(cn, "()V", "net/minecraft/core/NonNullList", "clear");
    }

    private static boolean patchSimpleContainerBeClear(ClassNode cn) {
        return patchClearToCollectionsFill(cn, "()V", "net/minecraft/core/NonNullList", "clear");
    }

    private static boolean patchContainerDataFallthrough(ClassNode cn) {
        MethodNode mn = findMethod(cn, "set", "(II)V");
        FieldInsnNode fluidIdPut = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD
                    && "fluidId".equals(fi.name) && "I".equals(fi.desc)) {
                if (fluidIdPut != null) {
                    throw new IllegalStateException("Multiple fluidId PUTFIELDs in " + cn.name);
                }
                fluidIdPut = fi;
            }
        }
        if (fluidIdPut == null) {
            throw new IllegalStateException("No fluidId PUTFIELD found in " + cn.name + "#set(II)V");
        }
        AbstractInsnNode next = fluidIdPut.getNext();
        while (next != null && (next instanceof LabelNode || next instanceof LineNumberNode || next instanceof FrameNode)) {
            next = next.getNext();
        }
        if (next != null && (next.getOpcode() == RETURN || next.getOpcode() == GOTO)) {
            return false; // already patched
        }
        mn.instructions.insert(fluidIdPut, new InsnNode(RETURN));
        return true;
    }
}
"""

ASM_TARGETS: dict[str, tuple[str, list[str]]] = {
    JAR_CC: (
        "cc",
        [
            "dan200/computercraft/shared/container/BasicContainer.class",
            "de/srendi/advancedperipherals/common/blocks/base/PeripheralBlockEntity.class",
        ],
    ),
    JAR_ES: (
        "es",
        [
            "cn/leolezury/eternalstarlight/common/block/entity/SimpleContainerBlockEntity.class",
        ],
    ),
    JAR_PB: (
        "pb",
        [
            "cy/jdkdigital/productivebees/container/BottlerContainer$1.class",
            "cy/jdkdigital/productivebees/container/CentrifugeContainer$1.class",
            "cy/jdkdigital/productivebees/container/HoneyGeneratorContainer$2.class",
        ],
    ),
}


def compile_asm_helper(work: Path) -> str:
    asm_cp = find_asm_classpath()
    if not asm_cp:
        raise RuntimeError("Could not locate OW2 ASM 9.x jars")
    src = work / "W4Mod30AsmPatcher.java"
    out = work / "classes"
    out.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(out), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{asm_cp}{os.pathsep}{out}"


def check_or_apply_json(jar_path: Path, apply: bool) -> tuple[int, int, dict[str, bytes]]:
    specs = JSON_REPLACEMENTS.get(jar_path.name, {})
    pending = 0
    already = 0
    replacements: dict[str, bytes] = {}
    if not specs:
        return 0, 0, replacements
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry, pairs in specs.items():
            raw = zf.read(entry)
            text = raw.decode("utf-8")
            updated = text
            changed = False
            all_applied = True
            for old, new in pairs:
                if old in updated:
                    updated = updated.replace(old, new)
                    changed = True
                    all_applied = False
                elif new not in updated:
                    raise RuntimeError(f"Neither old nor new token found in {jar_path.name}:{entry}: {old!r}")
            if changed:
                pending += 1
                if apply:
                    replacements[entry] = updated.encode("utf-8")
            elif all_applied:
                already += 1
    return pending, already, replacements


def rewrite_jar_preserving_stored(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".w4mod30.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise RuntimeError(f"Duplicate entry in source {jar_path.name}: {zi.filename}")
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in output {jar_path.name}")
            for zi in zchk.infolist():
                if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                    if zi.compress_type != zipfile.ZIP_STORED:
                        raise RuntimeError(f"JiJ entry not ZIP_STORED: {zi.filename}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def process_jar(jar_path: Path, mode: str, java_bin: str, cp: str, work: Path) -> tuple[int, int]:
    apply = mode == "apply"
    pending = 0
    already = 0
    replacements: dict[str, bytes] = {}

    if jar_path.name in ASM_TARGETS:
        kind, entries = ASM_TARGETS[jar_path.name]
        in_dir = work / f"in_{kind}"
        out_dir = work / f"out_{kind}"
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            for e in entries:
                dst = in_dir / e
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(e))
        proc = subprocess.run(
            [java_bin, "-cp", cp, "W4Mod30AsmPatcher", mode, kind, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"ASM patcher failed for {jar_path.name}:\n{proc.stdout}\n{proc.stderr}")
        line = proc.stdout.strip().splitlines()[-1]
        parts = dict(tok.split("=", 1) for tok in line.split() if "=" in tok)
        pending += int(parts["pending"])
        already += int(parts["already"])
        if apply and pending > 0:
            for e in entries:
                p = out_dir / e
                if p.exists():
                    replacements[e] = p.read_bytes()

    jp, ja, jrep = check_or_apply_json(jar_path, apply)
    pending += jp
    already += ja
    replacements.update(jrep)

    if apply and replacements:
        rewrite_jar_preserving_stored(jar_path, replacements)
    return pending, already


def run_self_test(jar_map: dict[str, Path], java_bin: str, cp: str) -> int:
    import shutil
    with tempfile.TemporaryDirectory(prefix="w4mod30_st_") as td:
        root = Path(td)
        run1 = root / "run1"
        run2 = root / "run2"
        run1.mkdir()
        run2.mkdir()
        idem_ok = True
        det_ok = True
        neg_ok = True

        for name, src in jar_map.items():
            a1 = run1 / name
            a2 = run2 / name
            shutil.copy2(src, a1)
            shutil.copy2(src, a2)
            p1, _ = process_jar(a1, "apply", java_bin, cp, root / f"w1a_{name}")
            sha1 = sha256_file(a1)
            p_chk, _ = process_jar(a1, "check", java_bin, cp, root / f"w1c_{name}")
            if p_chk != 0:
                idem_ok = False
            p2, _ = process_jar(a1, "apply", java_bin, cp, root / f"w1b_{name}")
            sha1b = sha256_file(a1)
            if p2 != 0 or sha1b != sha1:
                idem_ok = False
            process_jar(a2, "apply", java_bin, cp, root / f"w2a_{name}")
            sha2 = sha256_file(a2)
            if sha2 != sha1:
                det_ok = False
            verify_zip_integrity(a1)

        # Negative test: corrupt JSON entry on a copy of mowziesmobs must fail loudly
        neg = root / JAR_MM
        shutil.copy2(jar_map[JAR_MM], neg)
        rewrite_jar_preserving_stored(
            neg,
            {"assets/mowziesmobs/models/item/sol_visage_frame.json": b'{"broken": true}'},
        )
        try:
            process_jar(neg, "check", java_bin, cp, root / "wneg")
            neg_ok = False
        except RuntimeError:
            neg_ok = True

        print(f"SELF_TEST IDEM={idem_ok} DET={det_ok} NEG={neg_ok}")
        return 0 if (idem_ok and det_ok and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--cc-jar", type=Path, required=True)
    ap.add_argument("--es-jar", type=Path, required=True)
    ap.add_argument("--pb-jar", type=Path, required=True)
    ap.add_argument("--mm-jar", type=Path, required=True)
    args = ap.parse_args()

    jar_map = {
        JAR_CC: args.cc_jar,
        JAR_ES: args.es_jar,
        JAR_PB: args.pb_jar,
        JAR_MM: args.mm_jar,
    }
    for name, path in jar_map.items():
        if not path.is_file():
            raise FileNotFoundError(f"Missing {name}: {path}")
        if path.name != name:
            raise ValueError(f"Expected {name}, got {path.name}")

    java_bin = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4mod30_") as td:
        work = Path(td)
        cp = compile_asm_helper(work)
        if args.self_test:
            return run_self_test(jar_map, java_bin, cp)
        mode = "apply" if args.apply else "check"
        total_pending = 0
        total_already = 0
        for name, path in jar_map.items():
            p, a = process_jar(path, mode, java_bin, cp, work / name)
            total_pending += p
            total_already += a
            state = "PATCHED" if p == 0 else f"PENDING({p})"
            print(f"{name}: {state} (pending={p}, already={a})")
        print(f"SUMMARY mode={mode} pending={total_pending} already={total_already}")
        if mode == "check":
            return 0 if total_pending == 0 else 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
