#!/usr/bin/env python3
"""Wave-2 fix for Mekanism/MekaGenJEI 'Unknown ingredient type: ChemicalStack' JEI error spam (MC 26.4).

Root cause (3,664x ERROR in client logs during overlapping JEI-AsyncStart / reloads):
  `mekanism.client.recipe_viewer.jei.MekanismJEI.chemicalStackHelper` is a non-volatile
  static field overwritten on every `MekanismJEI.registerIngredients(...)` invocation with
  a new `ChemicalStackHelper`, which allocates a fresh anonymous `IIngredientType` instance
  (`ChemicalStackHelper$1`) that does NOT override `equals(Object)` or `hashCode()`.

  JEI's `RegisteredIngredients.typeToInfo` (`Object2ObjectOpenHashMap`) keys registered
  ingredient types by `equals`/`hashCode`. When an earlier `registerRecipes` pass reads the
  overwritten static `MekanismJEI.chemicalStackHelper.getIngredientType()` (via
  `BaseRecipeCategory.init:326` [3,646x], `MonoGasCategory` [10x], `GasBurningCategory` [4x],
  or `FusionFuelCategory` [4x]), lookup misses in `RegisteredIngredients.getIngredientInfo`
  and throws:
      java.lang.IllegalArgumentException: Unknown ingredient type: class mekanism.api.chemical.ChemicalStack

Fix (idempotent, deterministic, OW2 ASM 9.x, no COMPUTE_FRAMES, CheckClassAdapter + BasicVerifier):
  1. `mekanism/client/recipe_viewer/jei/ChemicalStackHelper$1`:
     - Add `public boolean equals(Object o)` returning `this == o || o instanceof ChemicalStackHelper$1`
     - Add `public int hashCode()` returning constant `0x4D454B43` ("MEKC")
     So every `ChemicalStackHelper$1` instance matches the chemical ingredient entry stored
     in its caller's `RegisteredIngredients` map, keeping that map's own `IngredientInfo`
     (helper, renderer, and per-world `RegistryLookup`) isolated and intact.
  2. `mekanism/client/recipe_viewer/jei/MekanismJEI`:
     - Mark static field `chemicalStackHelper` as `ACC_VOLATILE` for cross-thread visibility.

Usage:
  python -B port/tools/patch_w2_mekanism_chemical_type_26_4.py --check <jar_or_dir>... [--asm-dir <path>]
  python -B port/tools/patch_w2_mekanism_chemical_type_26_4.py --apply <jar_or_dir>... [--asm-dir <path>]
  python -B port/tools/patch_w2_mekanism_chemical_type_26_4.py --self-test [<jar>] [--asm-dir <path>]
Exit code: 0 up to date / applied / self-test pass, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
)

TYPE_CLASS = "mekanism/client/recipe_viewer/jei/ChemicalStackHelper$1.class"
PLUGIN_CLASS = "mekanism/client/recipe_viewer/jei/MekanismJEI.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchMekanismChemicalType {
    static final String TYPE_OWNER = "mekanism/client/recipe_viewer/jei/ChemicalStackHelper$1";
    static final String PLUGIN_OWNER = "mekanism/client/recipe_viewer/jei/MekanismJEI";
    static final String HELPER_FIELD = "chemicalStackHelper";
    static final String HELPER_DESC = "Lmekanism/client/recipe_viewer/jei/ChemicalStackHelper;";
    static final String EQUALS_DESC = "(Ljava/lang/Object;)Z";
    static final String HASH_DESC = "()I";
    static final int HASH_CONST = 0x4D454B43; // "MEKC"

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return f;
            }
        }
        return null;
    }

    static boolean isExpectedEquals(MethodNode m) {
        if (m == null || (m.access & Opcodes.ACC_PUBLIC) == 0 || (m.access & Opcodes.ACC_STATIC) != 0) {
            return false;
        }
        boolean hasInstanceOf = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && TYPE_OWNER.equals(ti.desc)) {
                hasInstanceOf = true;
            }
        }
        return hasInstanceOf;
    }

    static boolean isExpectedHashCode(MethodNode m) {
        if (m == null || (m.access & Opcodes.ACC_PUBLIC) == 0 || (m.access & Opcodes.ACC_STATIC) != 0) {
            return false;
        }
        boolean hasConst = false;
        boolean hasIReturn = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Integer.valueOf(HASH_CONST).equals(ldc.cst)) {
                hasConst = true;
            } else if (n.getOpcode() == Opcodes.IRETURN) {
                hasIReturn = true;
            }
        }
        return hasConst && hasIReturn;
    }

    static MethodNode buildEquals() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "equals", EQUALS_DESC, null, null);
        LabelNode lTrue = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TYPE_OWNER));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTrue);
        il.add(new FrameNode(
                Opcodes.F_NEW,
                2,
                new Object[] { TYPE_OWNER, "java/lang/Object" },
                0,
                new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 2;
        m.maxLocals = 2;
        return m;
    }

    static MethodNode buildHashCode() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", HASH_DESC, null, null);
        InsnList il = m.instructions;
        il.add(new LdcInsnNode(Integer.valueOf(HASH_CONST)));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 1;
        m.maxLocals = 1;
        return m;
    }

    static byte[] writeAndVerify(ClassNode cn, String label) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        int okMethods = 0;
        int failMethods = 0;
        for (MethodNode m : check.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
                okMethods++;
            } catch (Exception ex) {
                failMethods++;
                throw new IllegalStateException(
                        "BasicVerifier failed for " + check.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        System.out.println("VERIFY " + label + " ok=" + okMethods + " fail=" + failMethods);
        return out;
    }

    static void makeSynthetic(Path typePath, Path pluginPath, Path helperPath) throws Exception {
        ClassNode hc = new ClassNode(Opcodes.ASM9);
        hc.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER,
                "mekanism/client/recipe_viewer/jei/ChemicalStackHelper", null, "java/lang/Object", null);
        Files.write(helperPath, writeAndVerify(hc, "synthetic_helper"));

        ClassNode tc = new ClassNode(Opcodes.ASM9);
        tc.visit(Opcodes.V25, Opcodes.ACC_SUPER, TYPE_OWNER, null, "java/lang/Object",
                new String[] { "java/io/Serializable" });
        tc.visitField(Opcodes.ACC_FINAL, "lookup", "Ljava/lang/Object;", null, null);
        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(Ljava/lang/Object;)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, TYPE_OWNER, "lookup", "Ljava/lang/Object;"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        init.maxStack = 2;
        init.maxLocals = 2;
        tc.methods.add(init);
        Files.write(typePath, writeAndVerify(tc, "synthetic_type"));

        ClassNode pc = new ClassNode(Opcodes.ASM9);
        pc.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER, PLUGIN_OWNER, null, "java/lang/Object", null);
        pc.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_FIELD, HELPER_DESC, null, null);
        MethodNode pinit = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        pinit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        pinit.instructions.add(new InsnNode(Opcodes.RETURN));
        pinit.maxStack = 1;
        pinit.maxLocals = 1;
        pc.methods.add(pinit);
        Files.write(pluginPath, writeAndVerify(pc, "synthetic_plugin"));
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3 || args.length > 4) {
            throw new IllegalArgumentException("Expected <check|apply|mk-synthetic> <typeClass> <pluginClass> [helperClass]");
        }
        String mode = args[0];
        Path typePath = Path.of(args[1]);
        Path pluginPath = Path.of(args[2]);
        if ("mk-synthetic".equals(mode)) {
            if (args.length != 4) {
                throw new IllegalArgumentException("mk-synthetic requires <typeClass> <pluginClass> <helperClass>");
            }
            makeSynthetic(typePath, pluginPath, Path.of(args[3]));
            return;
        }
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            throw new IllegalArgumentException("Invalid mode: " + mode);
        }

        ClassNode typeNode = readClass(Files.readAllBytes(typePath));
        if (!TYPE_OWNER.equals(typeNode.name)) {
            throw new IllegalStateException("Unexpected type class name: " + typeNode.name);
        }
        MethodNode existingEq = findMethod(typeNode, "equals", EQUALS_DESC);
        MethodNode existingHash = findMethod(typeNode, "hashCode", HASH_DESC);
        boolean eqOk = isExpectedEquals(existingEq);
        boolean hashOk = isExpectedHashCode(existingHash);
        if (existingEq != null && !eqOk) {
            throw new IllegalStateException("Unexpected pre-existing ChemicalStackHelper$1.equals(Object)");
        }
        if (existingHash != null && !hashOk) {
            throw new IllegalStateException("Unexpected pre-existing ChemicalStackHelper$1.hashCode()");
        }
        boolean typeNeedsPatch = !(eqOk && hashOk);

        ClassNode pluginNode = readClass(Files.readAllBytes(pluginPath));
        if (!PLUGIN_OWNER.equals(pluginNode.name)) {
            throw new IllegalStateException("Unexpected plugin class name: " + pluginNode.name);
        }
        FieldNode helperField = findField(pluginNode, HELPER_FIELD, HELPER_DESC);
        if (helperField == null) {
            throw new IllegalStateException("Missing MekanismJEI.chemicalStackHelper field");
        }
        if ((helperField.access & Opcodes.ACC_FINAL) != 0) {
            throw new IllegalStateException("Unexpected final modifier on MekanismJEI.chemicalStackHelper");
        }
        boolean pluginNeedsPatch = (helperField.access & Opcodes.ACC_VOLATILE) == 0;

        if (!typeNeedsPatch && !pluginNeedsPatch) {
            System.out.println("STATUS=0 TYPE=ALREADY_PATCHED PLUGIN=ALREADY_PATCHED");
            return;
        }
        if (!apply) {
            System.out.println("STATUS=1 TYPE=" + (typeNeedsPatch ? "UNPATCHED" : "ALREADY_PATCHED")
                    + " PLUGIN=" + (pluginNeedsPatch ? "UNPATCHED" : "ALREADY_PATCHED"));
            return;
        }

        if (typeNeedsPatch) {
            if (!eqOk) {
                typeNode.methods.add(buildEquals());
            }
            if (!hashOk) {
                typeNode.methods.add(buildHashCode());
            }
            Files.write(typePath, writeAndVerify(typeNode, TYPE_OWNER));
        }
        if (pluginNeedsPatch) {
            helperField.access |= Opcodes.ACC_VOLATILE;
            Files.write(pluginPath, writeAndVerify(pluginNode, PLUGIN_OWNER));
        }
        System.out.println("STATUS=1 TYPE=" + (typeNeedsPatch ? "PATCHED" : "ALREADY_PATCHED")
                + " PLUGIN=" + (pluginNeedsPatch ? "PATCHED" : "ALREADY_PATCHED"));
    }
}
"""

RUNTIME_CHECK_SRC = r"""
import java.lang.reflect.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public final class RuntimeCheck {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        boolean synthetic = Boolean.parseBoolean(args[1]);
        try (URLClassLoader cl = new URLClassLoader(new URL[] { jar.toUri().toURL() }, RuntimeCheck.class.getClassLoader())) {
            Class<?> typeCls = cl.loadClass("mekanism.client.recipe_viewer.jei.ChemicalStackHelper$1");
            Object a;
            Object b;
            if (synthetic) {
                Constructor<?> ctor = typeCls.getDeclaredConstructor(Object.class);
                ctor.setAccessible(true);
                a = ctor.newInstance("worldA");
                b = ctor.newInstance("worldB");
            } else {
                Constructor<?> ctor = typeCls.getDeclaredConstructors()[0];
                ctor.setAccessible(true);
                a = ctor.newInstance(null, null);
                b = ctor.newInstance(null, null);
            }
            if (a == b) throw new AssertionError("Expected two distinct instances");
            if (!a.equals(a)) throw new AssertionError("Reflexivity failed");
            if (!a.equals(b) || !b.equals(a)) throw new AssertionError("Cross-instance equality failed");
            if (a.hashCode() != b.hashCode()) throw new AssertionError("hashCode mismatch");
            if (a.equals(null) || a.equals("other")) throw new AssertionError("Negative equals failed");
            Map<Object, String> map = new HashMap<>();
            map.put(a, "registered_info_1");
            if (!"registered_info_1".equals(map.get(b))) {
                throw new AssertionError("HashMap lookup with alternate instance failed");
            }
            if (synthetic) {
                Class<?> pluginCls = cl.loadClass("mekanism.client.recipe_viewer.jei.MekanismJEI");
                Field f = pluginCls.getDeclaredField("chemicalStackHelper");
                if (!Modifier.isVolatile(f.getModifiers())) {
                    throw new AssertionError("chemicalStackHelper is not volatile");
                }
            }
            System.out.println("RT_PASS eq=true hash=" + a.hashCode() + " mapHit=true volatileChecked=" + synthetic);
        }
    }
}
"""


def compile_helpers(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    patch_src = tmp / "PatchMekanismChemicalType.java"
    patch_src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(patch_src)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac PatchMekanismChemicalType failed:\n{res.stderr}")
    rt_src = tmp / "RuntimeCheck.java"
    rt_src.write_text(RUNTIME_CHECK_SRC, encoding="utf-8", newline="\n")
    res2 = subprocess.run(
        [javac, "-proc:none", "-d", str(tmp), str(rt_src)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res2.returncode != 0:
        raise RuntimeError(f"javac RuntimeCheck failed:\n{res2.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def is_target_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return TYPE_CLASS in names and PLUGIN_CLASS in names
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc not in seen and is_target_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def rewrite_jar_entries(jar_path: Path, replacements: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".w2_mekchem_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar_path: Path, java: str, cp: str, apply: bool, tmp: Path) -> int:
    tag = abs(hash(str(jar_path.resolve()))) % 1000000
    type_file = tmp / f"ChemicalStackHelper_1_{tag}.class"
    plugin_file = tmp / f"MekanismJEI_{tag}.class"
    with zipfile.ZipFile(jar_path, "r") as z:
        type_bytes_in = z.read(TYPE_CLASS)
        plugin_bytes_in = z.read(PLUGIN_CLASS)
    type_file.write_bytes(type_bytes_in)
    plugin_file.write_bytes(plugin_bytes_in)

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchMekanismChemicalType", mode, str(type_file), str(plugin_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchMekanismChemicalType failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    for ln in lines:
        if ln.startswith("VERIFY "):
            print(ln)
    status_line = next((ln for ln in lines if ln.startswith("STATUS=")), "")
    if not status_line:
        raise RuntimeError(f"Missing STATUS line from helper: {res.stdout}")
    changed = status_line.startswith("STATUS=1")
    detail = status_line.split(" ", 1)[1] if " " in status_line else status_line

    if not changed:
        print(f"ALREADY_PATCHED: {jar_path} ({detail})")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({detail})")
        return 1

    replacements: dict[str, bytes] = {}
    new_type = type_file.read_bytes()
    new_plugin = plugin_file.read_bytes()
    if new_type != type_bytes_in:
        replacements[TYPE_CLASS] = new_type
    if new_plugin != plugin_bytes_in:
        replacements[PLUGIN_CLASS] = new_plugin
    rewrite_jar_entries(jar_path, replacements)
    print(f"PATCHED: {jar_path} ({detail})")
    return 0


def run_self_test(src_jar: Path | None, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="w2_mekchem_st_") as td:
        tmp = Path(td)
        java, cp = compile_helpers(tmp, asm_cp)

        j1 = tmp / "copy1.jar"
        j2 = tmp / "copy2.jar"
        synthetic = src_jar is None
        if synthetic:
            st_type = tmp / "syn_type.class"
            st_plugin = tmp / "syn_plugin.class"
            st_helper = tmp / "syn_helper.class"
            gen = subprocess.run(
                [java, "-cp", cp, "PatchMekanismChemicalType", "mk-synthetic", str(st_type), str(st_plugin), str(st_helper)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if gen.returncode != 0:
                raise RuntimeError(f"mk-synthetic failed:\n{gen.stdout}\n{gen.stderr}")
            with zipfile.ZipFile(j1, "w") as z:
                for arcname, fp in (
                    ("mekanism/client/recipe_viewer/jei/ChemicalStackHelper.class", st_helper),
                    (TYPE_CLASS, st_type),
                    (PLUGIN_CLASS, st_plugin),
                ):
                    zi = zipfile.ZipInfo(arcname, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(zi, fp.read_bytes())
            j2.write_bytes(j1.read_bytes())
        else:
            j1.write_bytes(src_jar.read_bytes())
            j2.write_bytes(src_jar.read_bytes())

        before = process_jar(j1, java, cp, apply=False, tmp=tmp)
        apply1 = process_jar(j1, java, cp, apply=True, tmp=tmp)
        sha1 = sha256_file(j1)
        after = process_jar(j1, java, cp, apply=False, tmp=tmp)
        apply2 = process_jar(j1, java, cp, apply=True, tmp=tmp)
        sha2 = sha256_file(j1)

        _ = process_jar(j2, java, cp, apply=True, tmp=tmp)
        sha_det = sha256_file(j2)

        neg_rc = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), "--check", str(tmp / "missing.jar")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).returncode

        with zipfile.ZipFile(j1, "r") as z:
            tz = z.testzip()

        rt_msg = "SKIPPED"
        if synthetic:
            rt = subprocess.run(
                [java, "-cp", str(tmp), "RuntimeCheck", str(j1), "true"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if rt.returncode != 0:
                raise RuntimeError(f"RuntimeCheck failed:\n{rt.stdout}\n{rt.stderr}")
            rt_msg = rt.stdout.strip()

        idem = sha1 == sha2
        det = sha1 == sha_det
        ok = (
            before == 1
            and apply1 == 0
            and after == 0
            and apply2 == 0
            and idem
            and det
            and neg_rc == 2
            and tz is None
        )
        print(
            f"{'PASS' if ok else 'FAIL'}: BEFORE={before} APPLY1={apply1} AFTER={after} "
            f"APPLY2={apply2} IDEM={idem} DET={det} NEG=rc{neg_rc} testzip={tz} "
            f"SYNTHETIC={synthetic} {rt_msg}"
        )
        return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("targets", nargs="*", help="mods directory or Mekanism-Suite jar path(s)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    try:
        if args.self_test:
            src_jar = Path(args.targets[0]) if args.targets else None
            if src_jar is not None and not src_jar.is_file():
                print(f"ERROR: self-test jar not found: {src_jar}", file=sys.stderr)
                return 2
            return run_self_test(src_jar, args.asm_dir)

        if not args.targets:
            print("ERROR: at least one target jar or directory is required", file=sys.stderr)
            return 2

        jars = collect_targets(args.targets)
        if not jars:
            print(f"ERROR: No target Mekanism jars found in {args.targets}", file=sys.stderr)
            return 2

        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="w2_mekchem_") as td:
            java, cp = compile_helpers(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
