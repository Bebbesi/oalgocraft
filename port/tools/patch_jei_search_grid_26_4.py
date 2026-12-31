#!/usr/bin/env python3
"""Prevent invisible-border drag resizing from silently shrinking JEI ingredient grids
inside JEI-Suite-26.4.jar (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Root cause (Issue #1384):
  - When `drawBackground = NONE` (the pack default) and `guiResizeEnabled = true`,
    `IngredientGridResizer.getArea()` expands `grid.getBackgroundArea()` by +5 px and
    `ResizeHandle.at(...)` exposes an invisible 5 px drag strip along the grid edges.
  - Because `ConfigValueEditMode` is `IMMEDIATE`, any accidental edge drag (or drag while
    in a smaller window) immediately persists a shrunken `[ingredientList] maxRows` (e.g. 4)
    into the player's local `jei-client.ini` with no visible border, pinning the search bar
    at the bottom and leaving most of the vertical space blank across many pages.

Surgical fix:
  - In `mezz/jei/gui/overlay/ingredients/IngredientGridResizer.getHandle(DD)`, immediately
    after checking `clientConfig.guiResizeEnabled().get()`, return `ResizeHandle.NONE` if
    `!this.config.backgroundStyle().get().isEnabled()`.
  - Because `beginInput`, `isMouseOver`, `isOverResizeHandle`, and `requestCursor` all
    delegate to `getHandle(DD)`, this blocks phantom cursors, swallowed edge clicks, and
    accidental `maxRows`/`maxColumns` mutations across the ingredient list, bookmark list,
    and lookup history overlays when no border/background is drawn — while keeping drag
    resizing fully functional whenever a user enables `BACKGROUND`, `BORDER_ONLY`, or `GRID`.
  - Pair with `guiResizeEnabled = false` in `config/jei/client/default/jei-client.ini` so
    new installs default safely without changing `maxRows`/`maxColumns` or `[lookups]`.

Hard ASM & JAR invariants:
  - OW2 ASM 9.x (`ASM9`), `ClassReader.accept(cn, 0)` (NEVER `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Reuses the existing `ResizeHandle.NONE` `LabelNode`; zero new locals/branches/frames.
  - Verified with `CheckClassAdapter(new ClassWriter(0), true)` + `BasicVerifier` +
    unique `(name, desc)` member check + classfile `major <= 69`.
  - Strips `META-INF/*.{SF,RSA,DSA,EC}`, preserves `ZIP_STORED` on directories and
    `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`, writes atomically, verifies ZIP.

Usage:
  python port/tools/patch_jei_search_grid_26_4.py --check <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_jei_search_grid_26_4.py --apply <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_jei_search_grid_26_4.py --self-test [--jar <real-jei-jar>] [--asm-dir <dir>]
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

TARGET_ENTRY = "mezz/jei/gui/overlay/ingredients/IngredientGridResizer.class"
MARKER_FIELD = "oalgo$jeiGuardInvisibleResize"

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchJeiSearchGrid implements Opcodes {
    static final String OWNER = "mezz/jei/gui/overlay/ingredients/IngredientGridResizer";
    static final String MARKER = "oalgo$jeiGuardInvisibleResize";
    static final String GET_HANDLE_NAME = "getHandle";
    static final String GET_HANDLE_DESC = "(DD)Lmezz/jei/gui/elements/ResizeHandle;";

    static final String CLIENT_CONFIG = "mezz/jei/common/config/IClientConfig";
    static final String GRID_CONFIG = "mezz/jei/common/config/IIngredientGridConfig";
    static final String CONFIG_VALUE = "net/mezzdev/config/api/value/IConfigValue";
    static final String BG_STYLE = "mezz/jei/common/config/IngredientGridBackgroundStyle";
    static final String RESIZE_HANDLE = "mezz/jei/gui/elements/ResizeHandle";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchJeiSearchGrid <check|apply> <inClass> <outClass>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM9);
        // HARD INVARIANT: flags = 0 (NEVER EXPAND_FRAMES)
        cr.accept(cn, 0);

        boolean hasMarker = hasField(cn, MARKER, "Z");
        MethodNode getHandle = findMethod(cn, GET_HANDLE_NAME, GET_HANDLE_DESC);
        if (getHandle == null) {
            throw new IllegalStateException("Missing method " + OWNER + "." + GET_HANDLE_NAME + GET_HANDLE_DESC);
        }
        boolean hasGuard = hasBackgroundStyleGuard(getHandle);

        if (hasMarker && hasGuard) {
            verifyClassBytes(OWNER + ".class", raw);
            System.out.println("STATE=PATCHED");
            System.exit(0);
        }
        if (!apply) {
            System.out.println("STATE=PENDING marker=" + hasMarker + " guard=" + hasGuard);
            System.exit(1);
        }

        if (!hasGuard) {
            insertBackgroundStyleGuard(getHandle);
        }
        if (!hasMarker) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER,
                "Z",
                null,
                1
            ));
        }

        checkUniqueMembers(cn);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(OWNER + ".class", out);
        Files.write(Path.of(args[2]), out);
        System.out.println("STATE=APPLIED");
    }

    static void insertBackgroundStyleGuard(MethodNode mn) {
        AbstractInsnNode insertAfter = null;
        LabelNode noneTarget = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isField(n, GETFIELD, OWNER, "clientConfig", "L" + CLIENT_CONFIG + ";")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                AbstractInsnNode n5 = n4 == null ? null : nextReal(n4.getNext());
                if (isMethod(n1, INVOKEINTERFACE, CLIENT_CONFIG, "guiResizeEnabled", "()L" + CONFIG_VALUE + ";")
                        && isMethod(n2, INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;")
                        && n3 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "java/lang/Boolean".equals(ti.desc)
                        && isMethod(n4, INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z")
                        && n5 instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    if (!returnsResizeHandleNone(ji.label)) {
                        throw new IllegalStateException("IFEQ target does not return ResizeHandle.NONE");
                    }
                    insertAfter = n5;
                    noneTarget = ji.label;
                    break;
                }
            }
        }

        if (insertAfter == null || noneTarget == null) {
            throw new IllegalStateException("Could not match guiResizeEnabled() guard in " + OWNER + ".getHandle");
        }

        // Reuse the existing ResizeHandle.NONE LabelNode: zero new locals, zero new branches/FrameNodes.
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, OWNER, "config", "L" + GRID_CONFIG + ";"));
        guard.add(new MethodInsnNode(INVOKEINTERFACE, GRID_CONFIG, "backgroundStyle", "()L" + CONFIG_VALUE + ";", true));
        guard.add(new MethodInsnNode(INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;", true));
        guard.add(new TypeInsnNode(CHECKCAST, BG_STYLE));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, BG_STYLE, "isEnabled", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, noneTarget));
        mn.instructions.insert(insertAfter, guard);
    }

    static boolean returnsResizeHandleNone(LabelNode label) {
        AbstractInsnNode r0 = nextReal(label);
        AbstractInsnNode r1 = r0 == null ? null : nextReal(r0.getNext());
        return isField(r0, GETSTATIC, RESIZE_HANDLE, "NONE", "L" + RESIZE_HANDLE + ";")
                && r1 != null && r1.getOpcode() == ARETURN;
    }

    static boolean hasBackgroundStyleGuard(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, INVOKEINTERFACE, GRID_CONFIG, "backgroundStyle", "()L" + CONFIG_VALUE + ";")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                if (isMethod(n1, INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;")
                        && n2 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && BG_STYLE.equals(ti.desc)
                        && isMethod(n3, INVOKEVIRTUAL, BG_STYLE, "isEnabled", "()Z")
                        && n4 instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ
                        && returnsResizeHandleNone(ji.label)) {
                    return true;
                }
            }
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
                && fi.getOpcode() == opcode
                && owner.equals(fi.owner)
                && name.equals(fi.name)
                && desc.equals(fi.desc);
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

public final class GenSyntheticJeiResizer implements Opcodes {
    static final String OWNER = "mezz/jei/gui/overlay/ingredients/IngredientGridResizer";
    static final String CLIENT_CONFIG = "mezz/jei/common/config/IClientConfig";
    static final String GRID_CONFIG = "mezz/jei/common/config/IIngredientGridConfig";
    static final String CONFIG_VALUE = "net/mezzdev/config/api/value/IConfigValue";
    static final String BG_STYLE = "mezz/jei/common/config/IngredientGridBackgroundStyle";
    static final String RESIZE_HANDLE = "mezz/jei/gui/elements/ResizeHandle";

    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_FINAL | ACC_SUPER, OWNER, null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "config", "L" + GRID_CONFIG + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "clientConfig", "L" + CLIENT_CONFIG + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "getHandle", "(DD)L" + RESIZE_HANDLE + ";", null, null);
        mv.visitCode();
        Label lNone = new Label();
        Label lCont = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, OWNER, "clientConfig", "L" + CLIENT_CONFIG + ";");
        mv.visitMethodInsn(INVOKEINTERFACE, CLIENT_CONFIG, "guiResizeEnabled", "()L" + CONFIG_VALUE + ";", true);
        mv.visitMethodInsn(INVOKEINTERFACE, CONFIG_VALUE, "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/lang/Boolean");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false);
        mv.visitJumpInsn(IFEQ, lNone);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, OWNER, "config", "L" + GRID_CONFIG + ";");
        mv.visitMethodInsn(INVOKEINTERFACE, GRID_CONFIG, "maxRows", "()L" + CONFIG_VALUE + ";", true);
        mv.visitJumpInsn(IFNONNULL, lCont);
        mv.visitLabel(lNone);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitFieldInsn(GETSTATIC, RESIZE_HANDLE, "NONE", "L" + RESIZE_HANDLE + ";");
        mv.visitInsn(ARETURN);
        mv.visitLabel(lCont);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitFieldInsn(GETSTATIC, RESIZE_HANDLE, "NONE", "L" + RESIZE_HANDLE + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(Path.of(args[0]), cw.toByteArray());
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
                    if TARGET_ENTRY in zf.namelist():
                        seen.add(rc)
                        found.append(c)
            except zipfile.BadZipFile:
                continue
    return found


def run_asm(java: str, cp: str, mode: str, in_cls: Path, out_cls: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [java, "-Xverify:all", "-XX:AOTMode=off", "-cp", cp, "PatchJeiSearchGrid", mode, str(in_cls), str(out_cls)],
        capture_output=True,
        text=True,
    )


def rewrite_jar(jar_path: Path, patched_bytes: bytes) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_jei_tmp")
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
                data = patched_bytes if zi.filename == TARGET_ENTRY else zin.read(zi.filename)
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
        raw = zf.read(TARGET_ENTRY)
        has_sigs = any(is_signature_entry(name) for name in zf.namelist())
    in_cls = work_dir / "in.class"
    out_cls = work_dir / "out.class"
    if out_cls.exists():
        out_cls.unlink()
    in_cls.write_bytes(raw)

    mode = "apply" if apply else "check"
    res = run_asm(java, cp, mode, in_cls, out_cls)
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

    if out_cls.is_file():
        rewrite_jar(jar_path, out_cls.read_bytes())
        print(f"APPLY {jar_path.name}: APPLIED ({msg})")
        return 0

    if has_sigs:
        rewrite_jar(jar_path, raw)
        print(f"APPLY {jar_path.name}: STRIPPED_SIGS ({msg})")
        return 0

    print(f"APPLY {jar_path.name}: ALREADY_PATCHED ({msg})")
    return 0


def run_self_test(asm_dir: str | None, real_jar: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_jei_selftest_") as td:
        tdir = Path(td)
        java, cp = compile_java(tdir, asm_cp, "PatchJeiSearchGrid", JAVA_PATCHER_SRC)
        compile_java(tdir, asm_cp, "GenSyntheticJeiResizer", SYNTHETIC_GEN_SRC)

        syn_cls = tdir / "syn.class"
        subprocess.run([java, "-Xverify:all", "-XX:AOTMode=off", "-cp", cp, "GenSyntheticJeiResizer", str(syn_cls)], check=True)

        def make_syn_jar(path: Path) -> None:
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr(TARGET_ENTRY, syn_cls.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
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
    parser = argparse.ArgumentParser(description="Guard JEI IngredientGridResizer against invisible-border drags.")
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
        print(f"ERROR: no JAR containing {TARGET_ENTRY} found in {args.paths}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    worst = 0
    with tempfile.TemporaryDirectory(prefix="oalgo_jei_patch_") as td:
        tdir = Path(td)
        java, cp = compile_java(tdir, asm_cp, "PatchJeiSearchGrid", JAVA_PATCHER_SRC)
        for jar in targets:
            rc = process_jar(jar, args.apply, java, cp, tdir)
            if rc > worst:
                worst = rc
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
