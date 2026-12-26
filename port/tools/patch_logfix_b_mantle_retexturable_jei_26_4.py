#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Tinkers-Suite-26.4.jar.

Fixes two verified concurrency/teardown bugs:
  1. NERV-03a (P1): `RetexturableRecipeExtension.setRecipe` calls
     `Objects.requireNonNull(SafeClientAccess.getRegistryAccess())`, throwing NPE
     during JEI async startup on disconnect (2x ERROR in nerv Run 4). Replaces
     `requireNonNull` + `checkcast` with a null check that returns early cleanly.
  2. SRV-H2 (P1): `MeltingRecipeLookup` (`FLUIDS`) and `MeltingFuelLookup`
     (`RECIPES`) hold unsynchronized static `ArrayList` instances mutated from
     recipe constructors (`MeltingRecipe.<init>`, `MeltingFuel.<init>`) during
     parallel datapack recipe decoding (`ParallelMapTransformMixin`), causing
     intermittent boot-aborting `Index 1 out of bounds for length 0` on
     `tconstruct:smeltery/melting/metal/gold/cast`. Adds `ACC_SYNCHRONIZED` to
     the mutator, clear listener, and lookup-miss reader methods.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
and atomic JAR replacement.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Tinkers-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "slimeknights/mantle/plugin/jei/RetexturableRecipeExtension.class",
    "slimeknights/tconstruct/library/recipe/melting/MeltingRecipeLookup.class",
    "slimeknights/tconstruct/library/recipe/fuel/MeltingFuelLookup.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMantleRetexturableAndLookups {
    static final String RETEX_CLS = "slimeknights/mantle/plugin/jei/RetexturableRecipeExtension";
    static final String RETEX_MARKER = "oalgo$RetexturableNullGuard";
    static final String RETEX_METHOD = "setRecipe";
    static final String RETEX_DESC =
        "(Lnet/minecraft/world/item/crafting/RecipeHolder;"
        + "Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;"
        + "Lmezz/jei/api/gui/ingredient/ICraftingGridHelper;"
        + "Lmezz/jei/api/recipe/IFocusGroup;)V";

    static final String MELT_LOOKUP_CLS = "slimeknights/tconstruct/library/recipe/melting/MeltingRecipeLookup";
    static final String MELT_MARKER = "oalgo$MeltingLookupSync";

    static final String FUEL_LOOKUP_CLS = "slimeknights/tconstruct/library/recipe/fuel/MeltingFuelLookup";
    static final String FUEL_MARKER = "oalgo$MeltingFuelLookupSync";

    static final String[] TARGETS = {
        RETEX_CLS + ".class",
        MELT_LOOKUP_CLS + ".class",
        FUEL_LOOKUP_CLS + ".class"
    };

    static boolean hasMarker(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            name, "Z", null, Boolean.TRUE));
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] patchRetexturable(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = reqMethod(cn, RETEX_METHOD, RETEX_DESC);
        if (hasMarker(cn, RETEX_MARKER)) {
            if (checkOnly) return new byte[0];
            return null;
        }
        if (checkOnly) return null;

        int patched = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "slimeknights/mantle/client/SafeClientAccess".equals(mi.owner)
                    && "getRegistryAccess".equals(mi.name)
                    && "()Lnet/minecraft/core/RegistryAccess;".equals(mi.desc)) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof MethodInsnNode mReq
                        && mReq.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/util/Objects".equals(mReq.owner)
                        && "requireNonNull".equals(mReq.name)
                        && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mReq.desc)
                        && n2 instanceof TypeInsnNode cc
                        && cc.getOpcode() == Opcodes.CHECKCAST
                        && "net/minecraft/core/RegistryAccess".equals(cc.desc)
                        && n3 instanceof VarInsnNode st
                        && st.getOpcode() == Opcodes.ASTORE
                        && st.var == 7) {
                    InsnList repl = new InsnList();
                    LabelNode lOk = new LabelNode();
                    repl.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    repl.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                    repl.add(new InsnNode(Opcodes.RETURN));
                    repl.add(lOk);
                    repl.add(new FrameNode(Opcodes.F_NEW, 8, new Object[] {
                        RETEX_CLS,
                        "net/minecraft/world/item/crafting/RecipeHolder",
                        "mezz/jei/api/gui/builder/IRecipeLayoutBuilder",
                        "mezz/jei/api/gui/ingredient/ICraftingGridHelper",
                        "mezz/jei/api/recipe/IFocusGroup",
                        "slimeknights/mantle/recipe/crafting/ShapedRetexturedRecipe",
                        "net/minecraft/world/item/crafting/Ingredient",
                        "net/minecraft/core/RegistryAccess"
                    }, 0, new Object[0]));
                    mn.instructions.insert(n, repl);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    patched++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 requireNonNull(getRegistryAccess) in RetexturableRecipeExtension.setRecipe, got " + patched);
        }
        addMarker(cn, RETEX_MARKER);
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, RETEX_CLS);
        return out;
    }

    static byte[] patchSyncMethods(byte[] raw, String cls, String marker, String[][] methods, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean allSync = true;
        for (String[] md : methods) {
            MethodNode mn = reqMethod(cn, md[0], md[1]);
            if ((mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) allSync = false;
        }
        if (hasMarker(cn, marker)) {
            if (!allSync) throw new IllegalStateException("Marker present but methods not synchronized in " + cls);
            if (checkOnly) return new byte[0];
            return null;
        }
        if (checkOnly) return null;

        for (String[] md : methods) {
            MethodNode mn = reqMethod(cn, md[0], md[1]);
            mn.access |= Opcodes.ACC_SYNCHRONIZED;
        }
        addMarker(cn, marker);
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cls);
        return out;
    }

    static byte[] dispatch(String rel, byte[] raw, boolean checkOnly) throws Exception {
        if ((RETEX_CLS + ".class").equals(rel)) {
            return patchRetexturable(raw, checkOnly);
        }
        if ((MELT_LOOKUP_CLS + ".class").equals(rel)) {
            return patchSyncMethods(raw, MELT_LOOKUP_CLS, MELT_MARKER, new String[][] {
                { "addMeltingFluid", "(Lnet/minecraft/world/item/crafting/Ingredient;Lslimeknights/mantle/recipe/helper/FluidOutput;I)V" },
                { "lambda$static$1", "()V" },
                { "lambda$static$0", "(Lnet/minecraft/world/item/Item;)Lslimeknights/tconstruct/library/recipe/melting/MeltingRecipeLookup$MeltingFluid;" }
            }, checkOnly);
        }
        if ((FUEL_LOOKUP_CLS + ".class").equals(rel)) {
            return patchSyncMethods(raw, FUEL_LOOKUP_CLS, FUEL_MARKER, new String[][] {
                { "addFuel", "(Lslimeknights/tconstruct/library/recipe/fuel/MeltingFuel;)V" },
                { "lambda$static$1", "()V" },
                { "lambda$static$0", "(Lnet/minecraft/world/level/material/Fluid;)Lslimeknights/tconstruct/library/recipe/fuel/MeltingFuel;" }
            }, checkOnly);
        }
        throw new IllegalStateException("Unknown target: " + rel);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        if ("check".equals(mode)) {
            int ok = 0;
            for (String rel : TARGETS) {
                Path p = inDir.resolve(rel);
                if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
                if (dispatch(rel, Files.readAllBytes(p), true) != null) ok++;
            }
            if (ok == TARGETS.length) {
                System.out.println("CHECK_OK " + ok + "/" + TARGETS.length);
            } else {
                System.out.println("CHECK_PENDING " + ok + "/" + TARGETS.length);
                System.exit(1);
            }
            return;
        }
        int modified = 0;
        for (String rel : TARGETS) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
            byte[] out = dispatch(rel, Files.readAllBytes(p), false);
            if (out != null) {
                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, out);
                modified++;
            }
        }
        System.out.println("PATCHED=" + modified);
    }
}
"""


def _run_java_helper(
    mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None = None
) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchMantleRetexturableAndLookups.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchMantleRetexturableAndLookups", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class {rel} in {jar_path}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if zi.filename in seen or is_signature_entry(zi.filename):
                    continue
                seen.add(zi.filename)
                if zi.filename in replacements:
                    data = replacements[zi.filename]
                    dt = FIXED_ZIP_TIME
                    ctype = zipfile.ZIP_DEFLATED
                else:
                    data = zin.read(zi.filename)
                    dt = zi.date_time
                    ctype = zi.compress_type
                out_zi = zipfile.ZipInfo(zi.filename, date_time=dt)
                out_zi.compress_type = zipfile.ZIP_STORED if zi.is_dir() else ctype
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b""
                zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="mantle_retex_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        return res.returncode == 0, msg


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="mantle_retex_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        if not replacements:
            return "ALREADY_PATCHED", msg
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"classes={len(replacements)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="mantle_retex_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM jars")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar, args.asm_dir)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar, args.asm_dir)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
