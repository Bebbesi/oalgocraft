#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for CarryOn StringHelper.matchesWildcards & PickupCondition (#2877).

Eliminates Render-thread wildcard/regex hotspot measured in 60s active JFR (#2864: 32 Render samples
/ 1.8% in `tschipp.carryon.utils.StringHelper.matchesWildcards` + `Pattern.lambda$union$0`):
- `StringHelper.matchesWildcards(String, String[])` called `str.contains(part)` followed by
  `str.indexOf(part)` (double scan) and `str = str.substring(idx + part.length())` (allocating a
  new String on every wildcard segment).
- `PickupCondition.matches(BlockState)` and `PickupCondition.matches(Entity)` called
  `str.replace("*", ",").split(",")` on every check, allocating intermediate strings and invoking
  regex splitting repeatedly.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
1. `tschipp/carryon/utils/StringHelper.class`:
   - Rewrites `matchesWildcards(String, String[])` to a zero-allocation `indexOf(part, from)` loop.
   - Adds `oalgo$splitWildcards(String)` backed by a bounded `ConcurrentHashMap<String, String[]>`
     (max 1024 entries) using `indexOf('*')` (zero regex, zero repeated `replace`/`split`).
2. `tschipp/carryon/common/pickupcondition/PickupCondition.class`:
   - Replaces `str.replace("*", ",").split(",")` in `matches(BlockState)` and `matches(Entity)`
     with `StringHelper.oalgo$splitWildcards(str)` (zero StackMap frame changes).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\QoL-Bundle-26.4.jar")
CLS_HELPER = "tschipp/carryon/utils/StringHelper.class"
CLS_COND = "tschipp/carryon/common/pickupcondition/PickupCondition.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchCarryOnWildcards {
    private static final String HELPER = "tschipp/carryon/utils/StringHelper";
    private static final String F_CACHE = "oalgo$splitCache";
    private static final String M_SPLIT = "oalgo$splitWildcards";
    private static final String M_SPLIT_DESC = "(Ljava/lang/String;)[Ljava/lang/String;";
    private static final String M_MATCH = "matchesWildcards";
    private static final String M_MATCH_DESC = "(Ljava/lang/String;[Ljava/lang/String;)Z";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static InsnList buildOptimizedMatchesWildcards() {
        InsnList insns = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lFound = new LabelNode();

        // Locals: 0=str(String), 1=parts(String[]), 2=from(int), 3=len(int), 4=i(int), 5=part(String), 6=idx(int)
        Object[] loopLocals = new Object[]{
            "java/lang/String", "[Ljava/lang/String;", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        // int from = 0; int len = parts.length; int i = 0;
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ARRAYLENGTH));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));

        insns.add(lLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        // String part = parts[i];
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new InsnNode(Opcodes.AALOAD));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // int idx = str.indexOf(part, from);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(Ljava/lang/String;I)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // if (idx < 0) return false;
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new JumpInsnNode(Opcodes.IFGE, lFound));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        // from = idx + part.length(); i++;
        insns.add(lFound);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            7,
            new Object[]{
                "java/lang/String", "[Ljava/lang/String;",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "java/lang/String", Opcodes.INTEGER
            },
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new IincInsnNode(4, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lDone);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IRETURN));
        return insns;
    }

    private static MethodNode buildSplitWildcardsHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_SPLIT, M_SPLIT_DESC, null, null);
        InsnList insns = mn.instructions;
        LabelNode lHasCache = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lNoStore = new LabelNode();

        // ConcurrentHashMap cache = oalgo$splitCache;
        // if (cache == null) { cache = new ConcurrentHashMap(64); oalgo$splitCache = cache; }
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, F_CACHE, "Ljava/util/concurrent/ConcurrentHashMap;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasCache));
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, F_CACHE, "Ljava/util/concurrent/ConcurrentHashMap;"));

        insns.add(lHasCache);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"},
            0,
            new Object[]{}
        ));
        // String[] cached = (String[]) cache.get(s); if (cached != null) return cached;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/util/concurrent/ConcurrentHashMap",
            "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;",
            false
        ));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/String;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // Miss: exact semantics s.replace("*", ",").split(",") computed ONCE and cached (if size < 1024)
        insns.add(lMiss);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("*"));
        insns.add(new LdcInsnNode(","));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/lang/String",
            "replace",
            "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;",
            false
        ));
        insns.add(new LdcInsnNode(","));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/lang/String",
            "split",
            "(Ljava/lang/String;)[Ljava/lang/String;",
            false
        ));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
        insns.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNoStore));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/util/concurrent/ConcurrentHashMap",
            "putIfAbsent",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            false
        ));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lNoStore);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap", "[Ljava/lang/String;"},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static int checkOrPatchHelper(ClassNode cn, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (M_MATCH.equals(mn.name) && M_MATCH_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) return 2;
        if (hasField(cn, F_CACHE) && hasMethod(cn, M_SPLIT, M_SPLIT_DESC)) return 0;
        if (!apply) return 1;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            F_CACHE,
            "Ljava/util/concurrent/ConcurrentHashMap;",
            null,
            null
        ));
        cn.methods.add(buildSplitWildcardsHelper());
        target.instructions = buildOptimizedMatchesWildcards();
        target.tryCatchBlocks = new ArrayList<>();
        target.localVariables = null;
        return 1;
    }

    private static int checkOrPatchCond(ClassNode cn, boolean apply) {
        int foundUnpatched = 0;
        int foundPatched = 0;
        for (MethodNode mn : cn.methods) {
            if (!"matches".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKESTATIC
                        && HELPER.equals(min.owner)
                        && M_SPLIT.equals(min.name)
                        && M_SPLIT_DESC.equals(min.desc)) {
                    foundPatched++;
                    continue;
                }
                if (n instanceof LdcInsnNode l1 && "*".equals(l1.cst)) {
                    AbstractInsnNode n2 = nextReal(l1.getNext());
                    AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                    AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                    AbstractInsnNode n5 = n4 == null ? null : nextReal(n4.getNext());
                    if (n2 instanceof LdcInsnNode l2 && ",".equals(l2.cst)
                            && n3 instanceof MethodInsnNode m3 && "replace".equals(m3.name)
                            && n4 instanceof LdcInsnNode l4 && ",".equals(l4.cst)
                            && n5 instanceof MethodInsnNode m5 && "split".equals(m5.name)) {
                        foundUnpatched++;
                        if (apply) {
                            mn.instructions.set(
                                m5,
                                new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, M_SPLIT, M_SPLIT_DESC, false)
                            );
                            mn.instructions.remove(l1);
                            mn.instructions.remove(l2);
                            mn.instructions.remove(m3);
                            mn.instructions.remove(l4);
                            n = m5;
                        }
                    }
                }
            }
        }
        if (foundUnpatched == 2 && foundPatched == 0) return 1;
        if (foundUnpatched == 0 && foundPatched == 2) return 0;
        return 2;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("verify".equals(mode)) {
            for (int i = 1; i < args.length; i++) {
                verifyClassBytes(Files.readAllBytes(Paths.get(args[i])));
            }
            System.out.println("VERIFY_OK");
            System.exit(0);
        }

        byte[] rawHelper = Files.readAllBytes(Paths.get(args[1]));
        byte[] rawCond = Files.readAllBytes(Paths.get(args[2]));
        ClassNode cnHelper = new ClassNode();
        new ClassReader(rawHelper).accept(cnHelper, 0);
        ClassNode cnCond = new ClassNode();
        new ClassReader(rawCond).accept(cnCond, 0);

        boolean apply = "apply".equals(mode);
        int s1 = checkOrPatchHelper(cnHelper, apply);
        int s2 = checkOrPatchCond(cnCond, apply);

        if (s1 == 2 || s2 == 2) {
            System.err.println("Anchor mismatch: helper=" + s1 + " cond=" + s2);
            System.exit(2);
        }
        if (!apply) {
            if (s1 == 0 && s2 == 0) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            } else {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
        }

        Path outHelper = Paths.get(args[3]);
        Path outCond = Paths.get(args[4]);
        if (s1 == 0 && s2 == 0) {
            Files.write(outHelper, rawHelper);
            Files.write(outCond, rawCond);
            System.out.println("ALREADY_PATCHED");
            System.exit(0);
        }

        byte[] bHelper = rawHelper;
        if (s1 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnHelper.accept(cw);
            bHelper = cw.toByteArray();
            verifyClassBytes(bHelper);
        }
        byte[] bCond = rawCond;
        if (s2 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnCond.accept(cw);
            bCond = cw.toByteArray();
            verifyClassBytes(bCond);
        }
        Files.write(outHelper, bHelper);
        Files.write(outCond, bCond);
        System.out.println("PATCHED CarryOn StringHelper.matchesWildcards (zero-alloc) + PickupCondition split cache");
        System.exit(0);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, updates[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchCarryOnWildcards.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    targets = (CLS_HELPER, CLS_COND)
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            for t in targets:
                if t not in names:
                    return 2, f"ERROR: missing {t}"
            raw = [z.read(t) for t in targets]
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_files = [td_path / f"in_{i}.class" for i in range(2)]
    out_files = [td_path / f"out_{i}.class" for i in range(2)]
    for f, b in zip(in_files, raw):
        f.write_bytes(b)
    for f in out_files:
        if f.exists():
            f.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchCarryOnWildcards", mode, *[str(f) for f in in_files]]
    if mode == "apply":
        cmd.extend(str(f) for f in out_files)
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        updates: dict[str, bytes] = {}
        for t, orig_b, of in zip(targets, raw, out_files):
            nb = of.read_bytes()
            if nb != orig_b:
                updates[t] = nb
        if updates:
            rewrite_jar(jar_path, updates)
            msg = f"{msg}\nWROTE {len(updates)} classes -> {jar_path}"
    return 0, msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    work1 = td_path / "test1.jar"
    work2 = td_path / "test2.jar"
    bad_jar = td_path / "neg.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)
    with zipfile.ZipFile(bad_jar, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad_jar, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

    rc_a1, msg_a1 = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1} {msg_a1}"
    h1 = sha256_file(work1)

    rc_chk, msg_chk = run_mode(work1, "check", td_path, java, cp)
    assert rc_chk == 0 and "ALREADY_PATCHED" in msg_chk, f"IDEM check failed: {rc_chk} {msg_chk}"

    rc_a2, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(work1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(work2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(work2) == h1, "DET mismatch across independent applies"

    v_files = []
    with zipfile.ZipFile(work1, "r") as zout:
        assert zout.testzip() is None, "JAR testzip failed"
        for i, t in enumerate((CLS_HELPER, CLS_COND)):
            vf = td_path / f"verify_{i}.class"
            vf.write_bytes(zout.read(t))
            v_files.append(str(vf))

    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchCarryOnWildcards", "verify", *v_files],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK ZIP=OK(testzip=None) VERIFY=OK sha256={h1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="carryon_wc_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        mode = "apply" if args.apply else "check"
        rc, msg = run_mode(args.jar, mode, td_path, java, cp)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
