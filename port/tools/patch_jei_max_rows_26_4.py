#!/usr/bin/env python3
"""Expand JEI ingredient/bookmark grid default maxRows from 16 to 100 and auto-promote
stale default maxRows=16 configs inside JEI-Suite-26.4.jar (MC 26.4 / Java 25).

Root cause:
  - `mezz.jei.common.config.IngredientGridConfig.<init>` hardcodes
    `addInteger("maxRows", 16, 1, 100)`, leaving ~30% blank vertical space above the
    search bar on tall / high-res displays.
  - Because `config/jei/` is preserved across pack updates on existing player installs,
    updating `jei-client.ini` alone does not fix players whose existing file already has
    `maxRows = 16`.

Surgical fix:
  1. In `mezz/jei/common/config/IngredientGridConfig.<init>`, change the `maxRows`
     default from `16` (`BIPUSH 16`) to `100` (`BIPUSH 100`).
  2. In `mezz/jei/gui/overlay/ingredients/IngredientGridLayout`, add a synthetic helper
     `oalgo$effectiveMaxRows(IIngredientGridConfig)` that promotes the legacy default `16`
     to `100` for `IngredientGridConfig` instances (ingredient list & bookmark list only;
     `LookupHistoryGridConfig` is untouched and explicit user values != 16 are respected),
     and route both `config.maxRows().get()` sites in `calculateSize` through it.

Hard ASM & JAR invariants:
  - OW2 ASM 9.x (`ASM9`), `ClassReader.accept(cn, 0)` (NEVER `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Explicit `FrameNode(F_APPEND, ...)` in synthetic helper; zero frame changes in
    existing methods.
  - Verified with `CheckClassAdapter(new ClassWriter(0), true)` + `BasicVerifier` +
    unique `(name, desc)` member check + classfile `major <= 69`.
  - Strips `META-INF/*.{SF,RSA,DSA,EC}`, preserves `ZIP_STORED` on directories and
    `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`, writes atomically, verifies ZIP.

Usage:
  python port/tools/patch_jei_max_rows_26_4.py --check <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_jei_max_rows_26_4.py --apply <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_jei_max_rows_26_4.py --self-test [--jar <real-jei-jar>] [--asm-dir <dir>]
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

CONFIG_ENTRY = "mezz/jei/common/config/IngredientGridConfig.class"
LAYOUT_ENTRY = "mezz/jei/gui/overlay/ingredients/IngredientGridLayout.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchJeiMaxRows implements Opcodes {
    static final String CONFIG_OWNER = "mezz/jei/common/config/IngredientGridConfig";
    static final String LAYOUT_OWNER = "mezz/jei/gui/overlay/ingredients/IngredientGridLayout";
    static final String GRID_CONFIG_IFACE = "mezz/jei/common/config/IIngredientGridConfig";
    static final String CONFIG_VALUE = "net/mezzdev/config/api/value/IConfigValue";
    static final String CAT_BUILDER = "net/mezzdev/config/api/schema/builder/IConfigCategoryBuilder";
    static final String ADD_INT_DESC = "(Ljava/lang/String;III)Lnet/mezzdev/config/api/value/builder/IConfigValueBuilder;";
    static final String CONFIG_INIT_DESC =
            "(Lnet/mezzdev/config/api/schema/builder/IConfigCategoryBuilder;"
            + "Lmezz/jei/api/gui/placement/HorizontalAlignment;"
            + "Lmezz/jei/common/config/IngredientGridSharedConfig;)V";
    static final String CALC_SIZE_DESC =
            "(Lmezz/jei/common/config/IIngredientGridConfig;"
            + "Lmezz/jei/common/util/ImmutableRect2i;Z)"
            + "Lmezz/jei/common/util/ImmutableSize2i;";
    static final String HELPER_NAME = "oalgo$effectiveMaxRows";
    static final String HELPER_DESC = "(Lmezz/jei/common/config/IIngredientGridConfig;)I";
    static final String CONFIG_MARKER = "oalgo$jeiMaxRowsDefault";
    static final String LAYOUT_MARKER = "oalgo$jeiEffectiveMaxRows";

    public static void main(String[] args) throws Exception {
        if (args.length != 5) {
            System.err.println("Usage: PatchJeiMaxRows <check|apply> <cfgIn> <cfgOut> <layIn> <layOut>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] cfgRaw = Files.readAllBytes(Path.of(args[1]));
        byte[] layRaw = Files.readAllBytes(Path.of(args[3]));

        ClassReader cfgCr = new ClassReader(cfgRaw);
        ClassNode cfgCn = new ClassNode(ASM9);
        cfgCr.accept(cfgCn, 0);

        ClassReader layCr = new ClassReader(layRaw);
        ClassNode layCn = new ClassNode(ASM9);
        layCr.accept(layCn, 0);

        boolean cfgPatched = isConfigPatched(cfgCn);
        boolean layPatched = isLayoutPatched(layCn);

        if (cfgPatched && layPatched) {
            verifyClassBytes(CONFIG_OWNER + ".class", cfgRaw);
            verifyClassBytes(LAYOUT_OWNER + ".class", layRaw);
            System.out.println("STATE=PATCHED");
            System.exit(0);
        }
        if (!apply) {
            System.out.println("STATE=PENDING cfg=" + cfgPatched + " lay=" + layPatched);
            System.exit(1);
        }

        if (!cfgPatched) {
            patchConfig(cfgCn);
            checkUniqueMembers(cfgCn);
            ClassWriter cw = new ClassWriter(cfgCr, ClassWriter.COMPUTE_MAXS);
            cfgCn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(CONFIG_OWNER + ".class", out);
            Files.write(Path.of(args[2]), out);
        }

        if (!layPatched) {
            patchLayout(layCn);
            checkUniqueMembers(layCn);
            ClassWriter cw = new ClassWriter(layCr, ClassWriter.COMPUTE_MAXS);
            layCn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(LAYOUT_OWNER + ".class", out);
            Files.write(Path.of(args[4]), out);
        }

        System.out.println("STATE=APPLIED");
    }

    static boolean isConfigPatched(ClassNode cn) {
        if (!hasField(cn, CONFIG_MARKER, "Z")) {
            return false;
        }
        MethodNode init = findMethod(cn, "<init>", CONFIG_INIT_DESC);
        if (init == null) {
            return false;
        }
        return findMaxRowsDefaultInsn(init, 100) != null;
    }

    static void patchConfig(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", CONFIG_INIT_DESC);
        if (init == null) {
            throw new IllegalStateException("Missing " + CONFIG_OWNER + ".<init>" + CONFIG_INIT_DESC);
        }
        IntInsnNode target = findMaxRowsDefaultInsn(init, 16);
        if (target == null) {
            if (findMaxRowsDefaultInsn(init, 100) == null) {
                throw new IllegalStateException("Could not match addInteger(\"maxRows\", 16, 1, 100) in " + CONFIG_OWNER);
            }
        } else {
            target.operand = 100;
        }
        if (!hasField(cn, CONFIG_MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                CONFIG_MARKER,
                "Z",
                null,
                1
            ));
        }
    }

    static IntInsnNode findMaxRowsDefaultInsn(MethodNode mn, int expectedDefault) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "maxRows".equals(ldc.cst)) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                if (n1 instanceof IntInsnNode defInsn && defInsn.getOpcode() == BIPUSH && defInsn.operand == expectedDefault
                        && n2 != null && n2.getOpcode() == ICONST_1
                        && n3 instanceof IntInsnNode maxInsn && maxInsn.getOpcode() == BIPUSH && maxInsn.operand == 100
                        && isMethod(n4, INVOKEINTERFACE, CAT_BUILDER, "addInteger", ADD_INT_DESC)) {
                    return defInsn;
                }
            }
        }
        return null;
    }

    static boolean isLayoutPatched(ClassNode cn) {
        if (!hasField(cn, LAYOUT_MARKER, "Z")) {
            return false;
        }
        if (findMethod(cn, HELPER_NAME, HELPER_DESC) == null) {
            return false;
        }
        MethodNode calcSize = findMethod(cn, "calculateSize", CALC_SIZE_DESC);
        if (calcSize == null) {
            return false;
        }
        int calls = 0;
        for (AbstractInsnNode n = calcSize.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKESTATIC, LAYOUT_OWNER, HELPER_NAME, HELPER_DESC)) {
                calls++;
            }
        }
        return calls == 2;
    }

    static void patchLayout(ClassNode cn) {
        MethodNode calcSize = findMethod(cn, "calculateSize", CALC_SIZE_DESC);
        if (calcSize == null) {
            throw new IllegalStateException("Missing " + LAYOUT_OWNER + ".calculateSize" + CALC_SIZE_DESC);
        }

        if (findMethod(cn, HELPER_NAME, HELPER_DESC) == null) {
            cn.methods.add(buildEffectiveMaxRowsHelper());
        }

        int alreadyCalls = 0;
        for (AbstractInsnNode n = calcSize.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKESTATIC, LAYOUT_OWNER, HELPER_NAME, HELPER_DESC)) {
                alreadyCalls++;
            }
        }

        if (alreadyCalls != 2) {
            List<AbstractInsnNode[]> matches = new ArrayList<>();
            for (AbstractInsnNode n = calcSize.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isMethod(n, INVOKEINTERFACE, GRID_CONFIG_IFACE, "maxRows", "()L" + CONFIG_VALUE + ";")) {
                    AbstractInsnNode n1 = nextReal(n.getNext());
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                    AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                    if (isMethod(n1, INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;")
                            && n2 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "java/lang/Integer".equals(ti.desc)
                            && isMethod(n3, INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I")) {
                        matches.add(new AbstractInsnNode[]{n, n1, n2, n3});
                    }
                }
            }
            if (matches.size() != 2) {
                throw new IllegalStateException("Expected 2 maxRows().get().intValue() sites in calculateSize, found " + matches.size());
            }
            for (AbstractInsnNode[] m : matches) {
                calcSize.instructions.insertBefore(
                    m[0],
                    new MethodInsnNode(INVOKESTATIC, LAYOUT_OWNER, HELPER_NAME, HELPER_DESC, false)
                );
                for (AbstractInsnNode old : m) {
                    calcSize.instructions.remove(old);
                }
            }
        }

        if (!hasField(cn, LAYOUT_MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                LAYOUT_MARKER,
                "Z",
                null,
                1
            ));
        }
    }

    static MethodNode buildEffectiveMaxRowsHelper() {
        MethodNode mn = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        LabelNode lReturn = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, GRID_CONFIG_IFACE, "maxRows", "()L" + CONFIG_VALUE + ";", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new JumpInsnNode(IF_ICMPNE, lReturn));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, CONFIG_OWNER));
        il.add(new JumpInsnNode(IFEQ, lReturn));
        il.add(new IntInsnNode(BIPUSH, 100));
        il.add(new InsnNode(IRETURN));
        il.add(lReturn);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("DUP_FIELD " + cn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("DUP_METHOD " + cn.name + "." + m.name + m.desc);
            }
        }
    }

    static void verifyClassBytes(String label, byte[] bytes) throws Exception {
        if (bytes.length < 8) {
            throw new IllegalStateException("TRUNCATED_CLASS " + label);
        }
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("CLASS_MAJOR_GT_69 " + label + " major=" + major);
        }
        ClassReader vcr = new ClassReader(bytes);
        vcr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vcn = new ClassNode(ASM9);
        new ClassReader(bytes).accept(vcn, 0);
        checkUniqueMembers(vcn);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0
                    || m.instructions == null
                    || m.instructions.size() == 0) {
                continue;
            }
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
        }
    }
}
"""

SYNTHETIC_GEN_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public final class GenSyntheticJeiMaxRows implements Opcodes {
    static final String CONFIG_OWNER = "mezz/jei/common/config/IngredientGridConfig";
    static final String LAYOUT_OWNER = "mezz/jei/gui/overlay/ingredients/IngredientGridLayout";
    static final String GRID_CONFIG_IFACE = "mezz/jei/common/config/IIngredientGridConfig";
    static final String CONFIG_VALUE = "net/mezzdev/config/api/value/IConfigValue";
    static final String CAT_BUILDER = "net/mezzdev/config/api/schema/builder/IConfigCategoryBuilder";
    static final String VAL_BUILDER = "net/mezzdev/config/api/value/builder/IConfigValueBuilder";
    static final String ADD_INT_DESC = "(Ljava/lang/String;III)L" + VAL_BUILDER + ";";
    static final String CONFIG_INIT_DESC =
            "(L" + CAT_BUILDER + ";"
            + "Lmezz/jei/api/gui/placement/HorizontalAlignment;"
            + "Lmezz/jei/common/config/IngredientGridSharedConfig;)V";
    static final String CALC_SIZE_DESC =
            "(L" + GRID_CONFIG_IFACE + ";"
            + "Lmezz/jei/common/util/ImmutableRect2i;Z)"
            + "Lmezz/jei/common/util/ImmutableSize2i;";

    public static void main(String[] args) throws Exception {
        genConfig(Path.of(args[0]));
        genLayout(Path.of(args[1]));
    }

    static void genConfig(Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_SUPER, CONFIG_OWNER, null, "java/lang/Object", new String[]{GRID_CONFIG_IFACE});
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "maxRows", "L" + CONFIG_VALUE + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(0, "<init>", CONFIG_INIT_DESC, null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitLdcInsn("maxRows");
        mv.visitIntInsn(BIPUSH, 16);
        mv.visitInsn(ICONST_1);
        mv.visitIntInsn(BIPUSH, 100);
        mv.visitMethodInsn(INVOKEINTERFACE, CAT_BUILDER, "addInteger", ADD_INT_DESC, true);
        mv.visitMethodInsn(INVOKEINTERFACE, VAL_BUILDER, "build", "()L" + CONFIG_VALUE + ";", true);
        mv.visitFieldInsn(PUTFIELD, CONFIG_OWNER, "maxRows", "L" + CONFIG_VALUE + ";");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(out, cw.toByteArray());
    }

    static void genLayout(Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, LAYOUT_OWNER, null, "java/lang/Object", null);

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "calculateSize", CALC_SIZE_DESC, null, null);
        mv.visitCode();
        Label lSkip = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEINTERFACE, GRID_CONFIG_IFACE, "maxRows", "()L" + CONFIG_VALUE + ";", true);
        mv.visitMethodInsn(INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/lang/Integer");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false);
        mv.visitVarInsn(ISTORE, 3);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitJumpInsn(IFEQ, lSkip);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEINTERFACE, GRID_CONFIG_IFACE, "maxRows", "()L" + CONFIG_VALUE + ";", true);
        mv.visitMethodInsn(INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/lang/Integer");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false);
        mv.visitJumpInsn(IF_ICMPGE, lSkip);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);
        mv.visitLabel(lSkip);
        mv.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(out, cw.toByteArray());
    }
}
"""


def compile_java(work_dir: Path, asm_cp: str, name: str, source: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = work_dir / f"{name}.java"
    src.write_text(source, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-proc:none", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed for {name}:\n{res.stdout}\n{res.stderr}")
    return java, f"{work_dir}{os.pathsep}{asm_cp}"


def is_nested_jar(filename: str) -> bool:
    low = filename.lower()
    return low.endswith(".jar") and (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/"))


def find_jei_jars(raw_paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen or not c.is_file() or c.suffix.lower() != ".jar":
                continue
            try:
                with zipfile.ZipFile(c, "r") as zf:
                    names = set(zf.namelist())
                    if CONFIG_ENTRY in names and LAYOUT_ENTRY in names:
                        seen.add(rc)
                        found.append(c)
            except zipfile.BadZipFile:
                continue
    return found


def run_asm(
    java: str,
    cp: str,
    mode: str,
    cfg_in: Path,
    cfg_out: Path,
    lay_in: Path,
    lay_out: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            java,
            "-Xverify:all",
            "-XX:AOTMode=off",
            "-cp",
            cp,
            "PatchJeiMaxRows",
            mode,
            str(cfg_in),
            str(cfg_out),
            str(lay_in),
            str(lay_out),
        ],
        capture_output=True,
        text=True,
    )


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_jei_rows_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if zi.filename in seen:
                    continue
                seen.add(zi.filename)
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename, zin.read(zi.filename))
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.internal_attr = zi.internal_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if zi.is_dir() or is_nested_jar(zi.filename) or zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def process_jar(jar_path: Path, apply: bool, java: str, cp: str, work_dir: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        cfg_raw = zf.read(CONFIG_ENTRY)
        lay_raw = zf.read(LAYOUT_ENTRY)
        has_sigs = any(is_signature_entry(name) for name in zf.namelist())

    cfg_in = work_dir / "cfg_in.class"
    cfg_out = work_dir / "cfg_out.class"
    lay_in = work_dir / "lay_in.class"
    lay_out = work_dir / "lay_out.class"
    for p in (cfg_out, lay_out):
        if p.exists():
            p.unlink()
    cfg_in.write_bytes(cfg_raw)
    lay_in.write_bytes(lay_raw)

    mode = "apply" if apply else "check"
    res = run_asm(java, cp, mode, cfg_in, cfg_out, lay_in, lay_out)
    msg = (res.stdout + res.stderr).strip()

    if not apply:
        if res.returncode == 0:
            print(f"CHECK {jar_path.name}: PATCHED ({msg})")
            return 0
        if res.returncode == 1:
            print(f"CHECK {jar_path.name}: PENDING ({msg})")
            return 1
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2

    if res.returncode != 0:
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    if cfg_out.is_file():
        replacements[CONFIG_ENTRY] = cfg_out.read_bytes()
    if lay_out.is_file():
        replacements[LAYOUT_ENTRY] = lay_out.read_bytes()

    if replacements:
        rewrite_jar(jar_path, replacements)
        print(f"APPLY {jar_path.name}: APPLIED ({msg})")
        return 0

    if has_sigs:
        rewrite_jar(jar_path, {})
        print(f"APPLY {jar_path.name}: STRIPPED_SIGS ({msg})")
        return 0

    print(f"APPLY {jar_path.name}: ALREADY_PATCHED ({msg})")
    return 0


def run_self_test(asm_dir: str | None, real_jar: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_jei_rows_selftest_") as td:
        tdir = Path(td)
        java, cp = compile_java(tdir, asm_cp, "PatchJeiMaxRows", JAVA_PATCHER_SRC)
        compile_java(tdir, asm_cp, "GenSyntheticJeiMaxRows", SYNTHETIC_GEN_SRC)

        syn_cfg = tdir / "syn_cfg.class"
        syn_lay = tdir / "syn_lay.class"
        subprocess.run(
            [java, "-Xverify:all", "-XX:AOTMode=off", "-cp", cp, "GenSyntheticJeiMaxRows", str(syn_cfg), str(syn_lay)],
            check=True,
        )

        def make_syn_jar(path: Path) -> None:
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr(CONFIG_ENTRY, syn_cfg.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
                zf.writestr(LAYOUT_ENTRY, syn_lay.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
                zf.writestr("META-INF/TEST.SF", b"stale", compress_type=zipfile.ZIP_DEFLATED)
                zf.writestr("META-INF/jarjar/nested.jar", b"PK\x05\x06" + b"\x00" * 18, compress_type=zipfile.ZIP_STORED)

        j1 = tdir / "syn1.jar"
        j2 = tdir / "syn2.jar"
        make_syn_jar(j1)
        make_syn_jar(j2)

        assert process_jar(j1, False, java, cp, tdir) == 1, "synthetic pre-check must be 1"
        assert process_jar(j1, True, java, cp, tdir) == 0, "synthetic apply must be 0"
        h1 = sha256_file(j1)
        assert process_jar(j1, False, java, cp, tdir) == 0, "synthetic post-check must be 0"
        assert process_jar(j1, True, java, cp, tdir) == 0, "synthetic re-apply must be 0"
        assert sha256_file(j1) == h1, "synthetic idempotency hash mismatch"

        assert process_jar(j2, True, java, cp, tdir) == 0
        assert sha256_file(j2) == h1, "synthetic determinism hash mismatch"

        with zipfile.ZipFile(j1, "r") as zf:
            assert not any(is_signature_entry(n) for n in zf.namelist()), "signature entry not stripped"
            assert zf.getinfo("META-INF/jarjar/nested.jar").compress_type == zipfile.ZIP_STORED, "nested jar not STORED"
            assert zf.testzip() is None

        if real_jar:
            rj_src = Path(real_jar)
            rj1 = tdir / "real1.jar"
            rj2 = tdir / "real2.jar"
            shutil.copy2(rj_src, rj1)
            shutil.copy2(rj_src, rj2)
            assert process_jar(rj1, False, java, cp, tdir) == 1, "real pre-check must be 1"
            assert process_jar(rj1, True, java, cp, tdir) == 0, "real apply must be 0"
            rh1 = sha256_file(rj1)
            assert process_jar(rj1, False, java, cp, tdir) == 0, "real post-check must be 0"
            assert process_jar(rj1, True, java, cp, tdir) == 0, "real re-apply must be 0"
            assert sha256_file(rj1) == rh1, "real idempotency hash mismatch"
            assert process_jar(rj2, True, java, cp, tdir) == 0
            assert sha256_file(rj2) == rh1, "real determinism hash mismatch"
            with zipfile.ZipFile(rj1, "r") as zf:
                assert not any(is_signature_entry(n) for n in zf.namelist())
                for info in zf.infolist():
                    if is_nested_jar(info.filename):
                        assert info.compress_type == zipfile.ZIP_STORED
                assert zf.testzip() is None

        print("SELF_TEST_PASS IDEM=True DET=True REAL=" + str(bool(real_jar)))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Expand JEI default maxRows to 100 and auto-promote legacy maxRows=16.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff all target JARs are patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently in place")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic (and optional --jar) self-test")
    parser.add_argument("paths", nargs="*", help="JEI JAR file(s) or mods directory")
    parser.add_argument("--jar", default=None, help="Optional real JEI JAR copy for --self-test")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test(args.asm_dir, args.jar)

    if not args.paths:
        print("ERROR: at least one JAR or directory path is required", file=sys.stderr)
        return 2

    targets = find_jei_jars(args.paths)
    if not targets:
        print(f"ERROR: no JAR containing {CONFIG_ENTRY} and {LAYOUT_ENTRY} found in {args.paths}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    worst = 0
    with tempfile.TemporaryDirectory(prefix="oalgo_jei_rows_patch_") as td:
        tdir = Path(td)
        java, cp = compile_java(tdir, asm_cp, "PatchJeiMaxRows", JAVA_PATCHER_SRC)
        for jar in targets:
            rc = process_jar(jar, args.apply, java, cp, tdir)
            if rc > worst:
                worst = rc
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
