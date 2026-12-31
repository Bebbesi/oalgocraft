#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FarmersDelight-Suite-26.4.jar:
Implement CuttingBoardRecipe.placementInfo() using its input Ingredient instead of NOT_PLACEABLE.

Root cause:
  In the MC 26.4 port of Farmer's Delight (`vectorwing/farmersdelight/common/crafting/CuttingBoardRecipe`),
  `placementInfo()` was stubbed to unconditionally return `PlacementInfo.NOT_PLACEABLE`, which has an
  empty `ingredients()` list for every `farmersdelight:cutting` recipe in the pack (883 recipes), even
  though `this.input` holds the actual recipe `Ingredient` (still exposed via legacy `getIngredients()`).

  Because Create Central Kitchen uses the standard MC 26.4 `Recipe.placementInfo().ingredients()` API across
  Deployer automation (`CuttingBoardRecipeConverters.DEPLOYING`), Mechanical Saw automation (`SAWING` +
  `SawBlockEntityMixin`), Mechanical Arm insertion (`CuttingBoardArmInteractionPoint`), and JEI recipe
  categories (`CCKJeiPluginMixin`), returning `NOT_PLACEABLE` broke all four integrations and caused
  `NoSuchElementException` crashes on both Dedicated Server and Client.

  Because `CuttingBoardRecipe.isSpecial()` returns `true`, vanilla `RecipeManager` ignores its
  `placementInfo()` during recipe-book sync/finalization. Returning `PlacementInfo.create(this.input)`
  matches vanilla `SingleItemRecipe.placementInfo()` and restores all valid Cutting Board integrations
  while still returning `PlacementInfo.NOT_PLACEABLE` for empty/empty-tag ingredients.

Bytecode fix (ClassReader.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) + explicit FrameNodes only):
  - Add private transient synthetic field `oalgo$placementInfo:Lnet/minecraft/world/item/crafting/PlacementInfo;`.
  - Rewrite `CuttingBoardRecipe.placementInfo()` to lazily compute `PlacementInfo.create(this.input)`:
      - returns `PlacementInfo.NOT_PLACEABLE` if `this.input == null` or if `IllegalStateException` is thrown
        (e.g., unbound tag before tag binding) without caching `NOT_PLACEABLE`,
      - caches non-`NOT_PLACEABLE` results in `this.oalgo$placementInfo` for O(1) hot-path lookups.

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar and
existing stored entries kept ZIP_STORED, stale signatures stripped.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import atomic_replace, find_asm_classpath, find_java_tool, is_signature_entry, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

TARGET_CLASS = "vectorwing/farmersdelight/common/crafting/CuttingBoardRecipe.class"

JAVA_PATCHER_SRC = r"""
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class FdCuttingPlacementInfoPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CUTTING_RECIPE = "vectorwing/farmersdelight/common/crafting/CuttingBoardRecipe";
    static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    static final String PLACEMENT_INFO = "net/minecraft/world/item/crafting/PlacementInfo";
    static final String CACHE_FIELD = "oalgo$placementInfo";
    static final String PLACEMENT_INFO_DESC = "L" + PLACEMENT_INFO + ";";
    static final String INGREDIENT_DESC = "L" + INGREDIENT + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: FdCuttingPlacementInfoPatcher <check|apply> <CuttingBoardRecipe.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path clsPath = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(clsPath);
        ClassNode cn = readClass(raw);

        if (!validatePreconditions(cn)) {
            System.exit(RC_PRECOND_FAIL);
        }

        int state = classify(cn);
        if (state < 0) {
            System.exit(RC_PRECOND_FAIL);
        }

        if ("check".equals(mode)) {
            System.exit(state == 1 ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (state == 1) {
                System.exit(RC_OK);
            }
            patchClass(cn);
            byte[] out = writeAndVerify(raw, cn);
            Files.write(clsPath, out);
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    static boolean validatePreconditions(ClassNode cn) {
        if (!CUTTING_RECIPE.equals(cn.name)) {
            System.err.println("Unexpected class name: " + cn.name);
            return false;
        }
        if (findField(cn, "input", INGREDIENT_DESC) == null) {
            System.err.println("Missing CuttingBoardRecipe.input field");
            return false;
        }
        if (findMethod(cn, "placementInfo", "()" + PLACEMENT_INFO_DESC) == null) {
            System.err.println("Missing CuttingBoardRecipe.placementInfo() method");
            return false;
        }
        return true;
    }

    // Returns: 1 = already patched, 0 = unpatched stub (NOT_PLACEABLE), -1 = unexpected bytecode
    static int classify(ClassNode cn) {
        FieldNode cache = findField(cn, CACHE_FIELD, PLACEMENT_INFO_DESC);
        MethodNode mn = findMethod(cn, "placementInfo", "()" + PLACEMENT_INFO_DESC);
        List<AbstractInsnNode> r = realInsns(mn.instructions);

        boolean callsCreate = false;
        for (AbstractInsnNode n : r) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == INVOKESTATIC
                    && PLACEMENT_INFO.equals(m.owner)
                    && "create".equals(m.name)
                    && ("(" + INGREDIENT_DESC + ")" + PLACEMENT_INFO_DESC).equals(m.desc)) {
                callsCreate = true;
                break;
            }
        }

        if (cache != null && callsCreate) {
            return 1;
        }
        if (cache == null && r.size() == 2
                && r.get(0) instanceof FieldInsnNode f
                && f.getOpcode() == GETSTATIC
                && PLACEMENT_INFO.equals(f.owner)
                && "NOT_PLACEABLE".equals(f.name)
                && PLACEMENT_INFO_DESC.equals(f.desc)
                && r.get(1).getOpcode() == ARETURN) {
            return 0;
        }
        System.err.println("Unexpected CuttingBoardRecipe.placementInfo() bytecode");
        return -1;
    }

    static void patchClass(ClassNode cn) {
        if (findField(cn, CACHE_FIELD, PLACEMENT_INFO_DESC) == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC,
                    CACHE_FIELD,
                    PLACEMENT_INFO_DESC,
                    null,
                    null));
        }

        MethodNode mn = findMethod(cn, "placementInfo", "()" + PLACEMENT_INFO_DESC);
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        } else {
            mn.tryCatchBlocks = new ArrayList<>();
        }
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }

        // locals: 0=this (CuttingBoardRecipe), 1=PlacementInfo, 2=Ingredient
        Object[] locals2 = new Object[]{CUTTING_RECIPE, PLACEMENT_INFO};
        Object[] locals3 = new Object[]{CUTTING_RECIPE, PLACEMENT_INFO, INGREDIENT};

        LabelNode lCompute = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lCatch = new LabelNode();

        InsnList ins = mn.instructions;

        // PlacementInfo info = this.oalgo$placementInfo;
        // if (info != null) return info;
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, CUTTING_RECIPE, CACHE_FIELD, PLACEMENT_INFO_DESC));
        ins.add(new VarInsnNode(ASTORE, 1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new JumpInsnNode(IFNULL, lCompute));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new InsnNode(ARETURN));

        // Ingredient in = this.input;
        // if (in == null) return PlacementInfo.NOT_PLACEABLE;
        ins.add(lCompute);
        ins.add(new FrameNode(F_FULL, locals2.length, locals2, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, CUTTING_RECIPE, "input", INGREDIENT_DESC));
        ins.add(new VarInsnNode(ASTORE, 2));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new JumpInsnNode(IFNONNULL, lTryStart));
        ins.add(new FieldInsnNode(GETSTATIC, PLACEMENT_INFO, "NOT_PLACEABLE", PLACEMENT_INFO_DESC));
        ins.add(new InsnNode(ARETURN));

        // try { info = PlacementInfo.create(in); } catch (IllegalStateException) { return NOT_PLACEABLE; }
        ins.add(lTryStart);
        ins.add(new FrameNode(F_FULL, locals3.length, locals3, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKESTATIC, PLACEMENT_INFO, "create",
                "(" + INGREDIENT_DESC + ")" + PLACEMENT_INFO_DESC, false));
        ins.add(lTryEnd);

        ins.add(new VarInsnNode(ASTORE, 1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new FieldInsnNode(GETSTATIC, PLACEMENT_INFO, "NOT_PLACEABLE", PLACEMENT_INFO_DESC));
        ins.add(new JumpInsnNode(IF_ACMPEQ, lRet));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new FieldInsnNode(PUTFIELD, CUTTING_RECIPE, CACHE_FIELD, PLACEMENT_INFO_DESC));

        ins.add(lRet);
        ins.add(new FrameNode(F_FULL, locals3.length, locals3, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new InsnNode(ARETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(F_FULL, locals3.length, locals3, 1,
                new Object[]{"java/lang/IllegalStateException"}));
        ins.add(new InsnNode(POP));
        ins.add(new FieldInsnNode(GETSTATIC, PLACEMENT_INFO, "NOT_PLACEABLE", PLACEMENT_INFO_DESC));
        ins.add(new InsnNode(ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/IllegalStateException"));
    }

    static byte[] writeAndVerify(byte[] originalRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(originalRaw);
        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version " + major + " > 69 for " + cn.name);
        }

        String latin1 = new String(out, StandardCharsets.ISO_8859_1);
        if (latin1.contains("net/minecraft/client/")) {
            throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
        }

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode verified = readClass(out);
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : verified.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc + " in " + verified.name);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : verified.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + verified.name);
            }
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verified.name, mn);
        }
        return out;
    }
}
"""


def _compile_patcher(work_dir: pathlib.Path, asm_cp: str) -> str:
    src = work_dir / "FdCuttingPlacementInfoPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    javac = find_java_tool("javac")
    subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, str(src)],
        check=True,
    )
    return f"{work_dir}{os.pathsep}{asm_cp}"


def _rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL) as zout:
                for zi in entries:
                    name = zi.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_zi.external_attr = zi.external_attr
                    if zi.is_dir():
                        out_zi.compress_type = zipfile.ZIP_STORED
                        zout.writestr(out_zi, b"")
                        continue
                    is_jarjar = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                    if name in replacements:
                        data = replacements[name]
                        out_zi.compress_type = zipfile.ZIP_STORED if is_jarjar else zipfile.ZIP_DEFLATED
                    else:
                        data = zin.read(name)
                        keep_stored = is_jarjar or zi.compress_type == zipfile.ZIP_STORED
                        out_zi.compress_type = zipfile.ZIP_STORED if keep_stored else zipfile.ZIP_DEFLATED
                    if out_zi.compress_type == zipfile.ZIP_STORED:
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)

        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def _run_mode(jar_path: pathlib.Path, mode: str, asm_cp: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing target class in {jar_path} ({TARGET_CLASS})", file=sys.stderr)
            return 2
        cls_bytes = zf.read(TARGET_CLASS)

    with tempfile.TemporaryDirectory(prefix="fd_cutting_placement_") as tmp:
        tdir = pathlib.Path(tmp)
        cp = _compile_patcher(tdir, asm_cp)
        cls_file = tdir / "CuttingBoardRecipe.class"
        cls_file.write_bytes(cls_bytes)

        java_bin = find_java_tool("java")
        proc = subprocess.run(
            [java_bin, "-cp", cp, "FdCuttingPlacementInfoPatcher", mode, str(cls_file)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            return proc.returncode

        if mode == "apply":
            new_bytes = cls_file.read_bytes()
            if new_bytes == cls_bytes:
                return 0
            _rewrite_jar_deterministic(jar_path, {TARGET_CLASS: new_bytes})
        return 0


def _self_test(asm_cp: str) -> int:
    synth_src = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

public final class SynthCuttingBoardRecipe implements Opcodes {
    static final String CUTTING_RECIPE = "vectorwing/farmersdelight/common/crafting/CuttingBoardRecipe";
    static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    static final String PLACEMENT_INFO = "net/minecraft/world/item/crafting/PlacementInfo";

    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_SUPER, CUTTING_RECIPE, null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "input", "L" + INGREDIENT + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(L" + INGREDIENT + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(PUTFIELD, CUTTING_RECIPE, "input", "L" + INGREDIENT + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC, "placementInfo", "()L" + PLACEMENT_INFO + ";", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, PLACEMENT_INFO, "NOT_PLACEABLE", "L" + PLACEMENT_INFO + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(out.resolve("CuttingBoardRecipe.class"), cw.toByteArray());
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="fd_cutting_selftest_") as tmp:
        tdir = pathlib.Path(tmp)
        sfile = tdir / "SynthCuttingBoardRecipe.java"
        sfile.write_text(synth_src, encoding="utf-8", newline="\n")
        javac = find_java_tool("javac")
        java_bin = find_java_tool("java")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(sfile)], check=True)
        subprocess.run(
            [java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "SynthCuttingBoardRecipe", str(tdir)],
            check=True,
        )

        def make_jar(p: pathlib.Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL) as zf:
                zi = zipfile.ZipInfo(TARGET_CLASS, date_time=FIXED_ZIP_TIME)
                zf.writestr(zi, (tdir / "CuttingBoardRecipe.class").read_bytes())

        jar1 = tdir / "test1.jar"
        jar2 = tdir / "test2.jar"
        make_jar(jar1)
        make_jar(jar2)

        assert _run_mode(jar1, "check", asm_cp) == 1, "unpatched jar reported patched"
        assert _run_mode(jar1, "apply", asm_cp) == 0, "first apply failed"
        assert _run_mode(jar1, "check", asm_cp) == 0, "patched jar reported unpatched"
        h1 = sha256_file(jar1)
        assert _run_mode(jar1, "apply", asm_cp) == 0, "second apply failed"
        assert sha256_file(jar1) == h1, "idempotency hash mismatch"

        assert _run_mode(jar2, "apply", asm_cp) == 0, "second jar apply failed"
        assert sha256_file(jar2) == h1, "determinism hash mismatch"
        print(f"SELF-TEST PASS (IDEM=True DET=True SHA256={h1[:16]}...)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch Farmer's Delight CuttingBoardRecipe.placementInfo() to return PlacementInfo.create(input)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic self-test with CheckClassAdapter")
    parser.add_argument("--asm-cp", default=os.environ.get("ASM_CP", ""), help="Classpath containing ASM 9 jars")
    args = parser.parse_args()

    asm_cp = args.asm_cp or find_asm_classpath()
    if args.self_test:
        return _self_test(asm_cp)

    jar = pathlib.Path(args.check or args.apply)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2

    if args.check:
        rc = _run_mode(jar, "check", asm_cp)
        print(f"CHECK {jar}: {'APPLIED' if rc == 0 else 'MISSING' if rc == 1 else 'PRECOND_FAIL'}")
        return rc

    before = sha256_file(jar)
    rc = _run_mode(jar, "apply", asm_cp)
    if rc != 0:
        return rc
    after = sha256_file(jar)
    print(f"APPLY {jar}: {'PATCHED' if after != before else 'ALREADY_APPLIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
