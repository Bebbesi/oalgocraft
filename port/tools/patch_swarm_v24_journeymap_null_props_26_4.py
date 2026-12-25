#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for journeymap-neoforge-26.4-6.0.12.jar.

Fixes (#3850):
  - `journeymap/common/properties/PropertiesBase.updateFrom`:
    `CoreProperties` declares nullable `StringField` entries (`optionsManagerViewed`, `splashViewed`)
    with default `null`. Because `getGson()` uses `.serializeNulls()`, JourneyMap writes them as
    `null` and logs `WARN Bad configField entry during updateFrom(): optionsManagerViewed=null` /
    `splashViewed=null` on reload. When `otherField == null` for a non-empty key that maps to a
    declared field on `this` (`this.getConfigField(fieldName) != null`), skips the WARN and keeps
    the existing field untouched (preserving `null` semantics in `Fullscreen`/`ClientOptionsManager`).
    Unknown or empty keys continue logging the original WARN.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\journeymap-neoforge-26.4-6.0.12.jar")
TARGET_CLASS = "journeymap/common/properties/PropertiesBase.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchJourneyMapNullProps {
    static final String OWNER = "journeymap/common/properties/PropertiesBase";
    static final String GET_CFG_DESC = "(Ljava/lang/String;)Ljourneymap/common/properties/config/ConfigField;";

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        byte[] data = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("updateFrom") && m.desc.equals("(L" + OWNER + ";)V")) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing PropertiesBase.updateFrom");

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/google/common/base/Strings".equals(mi.owner)
                    && "isNullOrEmpty".equals(mi.name)) {
                AbstractInsnNode ifne = nextReal(mi);
                if (!(ifne instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNE)) {
                    throw new IllegalStateException("Unexpected insn after Strings.isNullOrEmpty");
                }
                AbstractInsnNode aload5 = nextReal(ifne);
                AbstractInsnNode ifnonnull = aload5 != null ? nextReal(aload5) : null;
                if (!(aload5 instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 5
                        && ifnonnull instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNONNULL)) {
                    throw new IllegalStateException("Unexpected null-field check pattern");
                }

                // Idempotency check
                AbstractInsnNode after1 = nextReal(j2);
                AbstractInsnNode after2 = after1 != null ? nextReal(after1) : null;
                AbstractInsnNode after3 = after2 != null ? nextReal(after2) : null;
                if (after1 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0
                        && after2 instanceof VarInsnNode vb && vb.getOpcode() == Opcodes.ALOAD && vb.var == 4
                        && after3 instanceof MethodInsnNode mc && OWNER.equals(mc.owner)
                        && "getConfigField".equals(mc.name) && GET_CFG_DESC.equals(mc.desc)) {
                    System.out.println("RESULT pending=0 already=1");
                    return;
                }

                // Locate loop-head label jumped to after warn(...)
                LabelNode loopHead = null;
                for (AbstractInsnNode w = j2.getNext(); w != null; w = w.getNext()) {
                    if (w instanceof MethodInsnNode mw
                            && OWNER.equals(mw.owner)
                            && "warn".equals(mw.name)
                            && "(Ljava/lang/String;)V".equals(mw.desc)) {
                        AbstractInsnNode gt = nextReal(mw);
                        if (gt instanceof JumpInsnNode gj && gj.getOpcode() == Opcodes.GOTO) {
                            loopHead = gj.label;
                            break;
                        }
                    }
                }
                if (loopHead == null) throw new IllegalStateException("Missing loop-head GOTO after warn()");

                if (!checkOnly) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getConfigField", GET_CFG_DESC, false));
                    ins.add(new JumpInsnNode(Opcodes.IFNONNULL, loopHead));
                    mn.instructions.insert(j2, ins);

                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    ClassNode vcn = new ClassNode();
                    new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
                    for (MethodNode m : vcn.methods) {
                        if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
                        new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
                    }
                    Files.write(work.resolve("out_0.class"), out);
                }
                System.out.println("RESULT pending=1 already=0");
                return;
            }
        }
        throw new IllegalStateException("Pattern not found in PropertiesBase.updateFrom");
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="jm_null_props_") as td:
        work = Path(td)
        src = work / "PatchJourneyMapNullProps.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS} in {jar_path}")
            (work / "in_0.class").write_bytes(zf.read(TARGET_CLASS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchJourneyMapNullProps", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchJourneyMapNullProps failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements = (
            {TARGET_CLASS: (work / "out_0.class").read_bytes()}
            if (not check_only and (work / "out_0.class").exists())
            else {}
        )
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path) -> int:
    _, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="jm_null_st_") as td:
        tdir = Path(td)
        a, b, c = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1, chk, h1 = apply_jar(a), check_jar(a), sha256_file(a)
        rc2, h2 = apply_jar(a), sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(c, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = [i.filename for i in zf.infolist()
                       if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                       and i.compress_type != zipfile.ZIP_STORED]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
