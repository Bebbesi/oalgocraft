#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 patcher for AE2-Suite-26.4.jar (#4034):
- Guards appeng/client/integrations/jei/JEIPlugin#onRuntimeAvailable(IJeiRuntime)
  so it only calls IIngredientManager.removeIngredientsAtRuntime(...) with
  FacadeCreativeTab.getDisplayItems() when the returned collection is non-null
  and non-empty.

Prevents IllegalArgumentException("ingredients must not be empty.") on clients
with an unguarded JEI build or when FacadeCreativeTab has not populated display
items yet (e.g. AE2 JEIPlugin.onRuntimeAvailable:332).

OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS,
CheckClassAdapter, and BasicVerifier; reuses existing branch target LabelNode
and FrameNode at return; preserves ZIP_STORED on META-INF/jarjar/*.jar;
atomic rewrite.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, sha256_file, verify_zip_integrity

TARGET_CLASS = "appeng/client/integrations/jei/JEIPlugin.class"

PATCHER_JAVA = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Ae2JeiEmptyFacadesPatcher {
    private static final String DESC = "(Lmezz/jei/api/runtime/IJeiRuntime;)V";
    private static final String FACADE_TAB = "appeng/core/FacadeCreativeTab";
    private static final String JEI_RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    private static final String ING_MGR = "mezz/jei/api/runtime/IIngredientManager";
    private static final String ING_TYPE = "mezz/jei/api/ingredients/IIngredientType";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("onRuntimeAvailable") && m.desc.equals(DESC)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing JEIPlugin#onRuntimeAvailable" + DESC);
        }

        boolean already = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("java/util/Collection")
                    && mi.name.equals("isEmpty")
                    && mi.desc.equals("()Z")) {
                already = true;
                break;
            }
        }

        if ("check".equals(mode)) {
            if (already) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }

        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        Path outPath = Path.of(args[2]);
        if (already) {
            Files.write(outPath, raw);
            System.out.println("NOOP");
            return;
        }

        MethodInsnNode getItems = null;
        MethodInsnNode removeCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(FACADE_TAB)
                    && mi.name.equals("getDisplayItems")
                    && mi.desc.equals("()Ljava/util/Collection;")) {
                getItems = mi;
            } else if (getItems != null
                    && n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals(ING_MGR)
                    && mi.name.equals("removeIngredientsAtRuntime")
                    && mi.desc.equals("(L" + ING_TYPE + ";Ljava/util/Collection;)V")) {
                removeCall = mi;
                break;
            }
        }
        if (getItems == null || removeCall == null) {
            throw new IllegalStateException("Expected FacadeCreativeTab.getDisplayItems -> removeIngredientsAtRuntime sequence not found");
        }

        // Find aload_1 starting the removeIngredientsAtRuntime block.
        AbstractInsnNode getMgr = prevReal(prevReal(getItems));
        AbstractInsnNode aload1 = prevReal(getMgr);
        if (!(aload1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)
                || !(getMgr instanceof MethodInsnNode miMgr && miMgr.owner.equals(JEI_RUNTIME) && miMgr.name.equals("getIngredientManager"))) {
            throw new IllegalStateException("Unexpected instruction layout before FacadeCreativeTab.getDisplayItems");
        }

        // Reuse existing LabelNode before RETURN (already has FrameNode [this, IJeiRuntime]).
        LabelNode endLabel = null;
        for (AbstractInsnNode n = removeCall.getNext(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) {
                endLabel = ln;
                break;
            }
            if (n.getOpcode() >= 0) {
                break;
            }
        }
        if (endLabel == null) {
            throw new IllegalStateException("Existing branch target label after removeIngredientsAtRuntime not found");
        }

        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FACADE_TAB, "getDisplayItems", "()Ljava/util/Collection;", false));
        guard.add(new VarInsnNode(Opcodes.ASTORE, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, endLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, endLabel));

        mn.instructions.insertBefore(aload1, guard);
        mn.instructions.set(getItems, new VarInsnNode(Opcodes.ALOAD, 2));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            new Analyzer<BasicValue>(new BasicVerifier()).analyze(check.name, m);
        }

        Files.write(outPath, out);
        System.out.println("PATCHED_OK");
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }
}
"""


def _compile_patcher(td: Path, asm_jars: list[str]) -> Path:
    javac = find_java_tool("javac")
    pdir = td / "patcher"
    pdir.mkdir(parents=True, exist_ok=True)
    src = pdir / "Ae2JeiEmptyFacadesPatcher.java"
    src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    cp = ";".join(asm_jars) if sys.platform == "win32" else ":".join(asm_jars)
    subprocess.run([javac, "--release", "25", "-cp", cp, "-d", str(pdir), str(src)], check=True)
    return pdir


def _run_java(mode: str, in_cls: Path, out_cls: Path | None, pdir: Path, asm_jars: list[str]) -> subprocess.CompletedProcess[str]:
    java_bin = find_java_tool("java")
    sep = ";" if sys.platform == "win32" else ":"
    cp = sep.join([str(pdir), *asm_jars])
    cmd = [java_bin, "-cp", cp, "Ae2JeiEmptyFacadesPatcher", mode, str(in_cls)]
    if out_cls is not None:
        cmd.append(str(out_cls))
    return subprocess.run(cmd, capture_output=True, text=True)


def _check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def _check_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_paths()
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        pdir = _compile_patcher(td, asm_jars)
        in_cls = td / "JEIPlugin.class"
        in_cls.write_bytes(raw)
        res = _run_java("check", in_cls, None, pdir, asm_jars)
        out = (res.stdout + res.stderr).strip()
        if res.returncode == 0:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        if res.returncode == 1:
            print(f"UNPATCHED: {jar_path.name}")
            return 1
        print(f"ERROR: {out}", file=sys.stderr)
        return 2


def _apply_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_paths()
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        pdir = _compile_patcher(td, asm_jars)
        in_cls = td / "JEIPlugin_in.class"
        out_cls = td / "JEIPlugin_out.class"
        in_cls.write_bytes(raw)
        res = _run_java("apply", in_cls, out_cls, pdir, asm_jars)
        if res.returncode != 0:
            print((res.stdout + res.stderr).strip(), file=sys.stderr)
            return res.returncode
        if res.stdout.strip() == "NOOP":
            print(f"NOOP (already patched): {jar_path.name}")
            return 0
        patched = out_cls.read_bytes()

        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin:
                seen: set[str] = set()
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    for info in zin.infolist():
                        fn = info.filename
                        if fn in seen:
                            raise ValueError(f"Duplicate entry in {jar_path.name}: {fn}")
                        seen.add(fn)
                        ni = zipfile.ZipInfo(fn, date_time=info.date_time)
                        if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                            ni.compress_type = zipfile.ZIP_STORED
                        elif info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                            ni.compress_type = zipfile.ZIP_STORED
                        else:
                            ni.compress_type = zipfile.ZIP_DEFLATED
                        ni.external_attr = info.external_attr
                        ni.internal_attr = info.internal_attr
                        ni.create_system = info.create_system
                        ni.comment = info.comment
                        ni.extra = info.extra
                        zout.writestr(ni, patched if fn == TARGET_CLASS else zin.read(fn))
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        except BaseException:
            if tmp_jar.exists():
                try:
                    tmp_jar.unlink()
                except OSError:
                    pass
            raise
    print(f"PATCHED: {jar_path.name} (SHA256={sha256_file(jar_path)})")
    return 0


def _self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        c1 = td / "c1.jar"
        c2 = td / "c2.jar"
        neg = td / "neg.jar"
        shutil.copy2(src_jar, c1)
        shutil.copy2(src_jar, c2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc0 = _check_jar(c1)
        if rc0 != 1:
            print(f"SELF_TEST_FAIL: expected unpatched rc=1, got {rc0}", file=sys.stderr)
            return 2
        rc1 = _apply_jar(c1)
        sha1 = sha256_file(c1)
        rc_chk = _check_jar(c1)
        rc2 = _apply_jar(c1)
        sha1b = sha256_file(c1)
        idem = (rc1 == 0) and (rc_chk == 0) and (rc2 == 0) and (sha1 == sha1b)

        rc_d = _apply_jar(c2)
        sha2 = sha256_file(c2)
        det = (rc_d == 0) and (sha1 == sha2)

        rc_neg_c = _check_jar(neg)
        rc_neg_a = _apply_jar(neg)
        neg_ok = (rc_neg_c != 0) and (rc_neg_a != 0)

        bad_jij = _check_jij(c1)
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))

        print(f"SELF_TEST: IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} dups={dups} sha={sha1}")
        return 0 if (idem and det and neg_ok and tz is None and bad_jij == 0 and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Guard AE2 JEIPlugin.onRuntimeAvailable against empty facade list")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return _self_test(jar_path)
    if args.check:
        return _check_jar(jar_path)
    return _apply_jar(jar_path)


if __name__ == "__main__":
    sys.exit(main())
