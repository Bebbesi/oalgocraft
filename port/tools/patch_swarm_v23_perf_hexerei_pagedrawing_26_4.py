#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Hexerei PageDrawing per-frame allocations (#3129 Wave B1).

Eliminates per-frame render allocations in `net/joefoxe/hexerei/data/books/PageDrawing`:
- Replaces all 26 `new Random(seed)` allocations with a `ThreadLocal<Random>` scratch (`setSeed(seed)`)
  preserving 100% bit-exact deterministic cycling with zero heap allocations.
- Replaces all 52 `Identifier.parse(String)` calls with a `ConcurrentHashMap<String, Identifier>` cache.
- Hoists `Pattern.compile` for `String.replaceAll` (`drawBaseButtons` / `drawBaseButtonsGui`) and
  `String.split` (`wrapParagraphLines`) into a `ConcurrentHashMap<String, Pattern>` cache.

Preserves prior `#491` `PageDrawingEvents.clientTickEvent` optimization.
OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero StackMapTable changes).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\hexerei-26.4.jar")
TARGET_CLASS = "net/joefoxe/hexerei/data/books/PageDrawing.class"
HELPER_CLASS = "net/joefoxe/hexerei/data/books/OalgoPageDrawingFast.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

ID_STUB_SRC = r"""
package net.minecraft.resources;
public final class Identifier {
    public static Identifier parse(String s) { return null; }
}
"""

HELPER_RUNTIME_SRC = r"""
package net.joefoxe.hexerei.data.books;

import java.util.Random;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import net.minecraft.resources.Identifier;

public final class OalgoPageDrawingFast {
    private static final ThreadLocal<Random> TL_RANDOM = ThreadLocal.withInitial(Random::new);
    private static final ConcurrentHashMap<String, Identifier> ID_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<String, Pattern> PATTERN_CACHE = new ConcurrentHashMap<>(16);

    private OalgoPageDrawingFast() {}

    public static Random seededRandom(long seed) {
        Random r = TL_RANDOM.get();
        r.setSeed(seed);
        return r;
    }

    public static Identifier parseId(String raw) {
        Identifier cached = ID_CACHE.get(raw);
        if (cached != null) return cached;
        Identifier parsed = Identifier.parse(raw);
        if (ID_CACHE.size() < 2048) {
            ID_CACHE.putIfAbsent(raw, parsed);
        }
        return parsed;
    }

    private static Pattern pattern(String regex) {
        Pattern p = PATTERN_CACHE.get(regex);
        if (p != null) return p;
        p = Pattern.compile(regex);
        if (PATTERN_CACHE.size() < 128) {
            PATTERN_CACHE.putIfAbsent(regex, p);
        }
        return p;
    }

    public static String replaceAll(String input, String regex, String replacement) {
        return pattern(regex).matcher(input).replaceAll(replacement);
    }

    public static String[] split(String input, String regex) {
        return pattern(regex).split(input, 0);
    }
}
"""

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchHexereiPageDrawing {
    private static final String OWNER = "net/joefoxe/hexerei/data/books/PageDrawing";
    private static final String HELPER = "net/joefoxe/hexerei/data/books/OalgoPageDrawingFast";
    private static final String ID_OWNER = "net/minecraft/resources/Identifier";
    private static final String ID_DESC = "Lnet/minecraft/resources/Identifier;";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            an.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] inBytes = Files.readAllBytes(Paths.get(args[1]));
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!OWNER.equals(cn.name)) System.exit(2);

        int helperCalls = 0;
        int rawTargets = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min) {
                    if (HELPER.equals(min.owner)) {
                        helperCalls++;
                    } else if ("java/util/Random".equals(min.owner) && "<init>".equals(min.name) && "(J)V".equals(min.desc)) {
                        rawTargets++;
                    } else if (ID_OWNER.equals(min.owner) && "parse".equals(min.name)
                            && ("(Ljava/lang/String;)" + ID_DESC).equals(min.desc)) {
                        rawTargets++;
                    } else if ("java/lang/String".equals(min.owner) && "replaceAll".equals(min.name)
                            && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(min.desc)) {
                        rawTargets++;
                    } else if ("java/lang/String".equals(min.owner) && "split".equals(min.name)
                            && "(Ljava/lang/String;)[Ljava/lang/String;".equals(min.desc)) {
                        rawTargets++;
                    }
                }
            }
        }

        if ("check".equals(mode)) {
            if (rawTargets == 0 && helperCalls >= 70) {
                System.out.println("ALREADY_PATCHED helperCalls=" + helperCalls);
                System.exit(0);
            }
            if (helperCalls == 0 && rawTargets >= 70) {
                System.out.println("UNPATCHED rawTargets=" + rawTargets);
                System.exit(1);
            }
            System.err.println("Unexpected state helperCalls=" + helperCalls + " rawTargets=" + rawTargets);
            System.exit(2);
        }

        Path outPath = Paths.get(args[2]);
        if (rawTargets == 0 && helperCalls >= 70) {
            Files.write(outPath, inBytes);
            System.out.println("ALREADY_PATCHED helperCalls=" + helperCalls);
            System.exit(0);
        }

        int randCount = 0, idCount = 0, rxCount = 0;
        for (MethodNode mn : cn.methods) {
            // 1. Rewrite NEW java/util/Random; DUP; <seed>; INVOKESPECIAL Random.<init>(J)V
            List<MethodInsnNode> randInits = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/Random".equals(min.owner) && "<init>".equals(min.name)
                        && "(J)V".equals(min.desc)) {
                    randInits.add(min);
                }
            }
            for (MethodInsnNode initCall : randInits) {
                // Walk backward in the same basic block to find matching NEW java/util/Random + DUP
                TypeInsnNode newNode = null;
                InsnNode dupNode = null;
                int steps = 0;
                for (AbstractInsnNode cur = initCall.getPrevious(); cur != null && steps < 25; cur = cur.getPrevious()) {
                    int t = cur.getType();
                    if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) {
                        continue;
                    }
                    steps++;
                    if (cur instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW
                            && "java/util/Random".equals(tin.desc)) {
                        AbstractInsnNode nxt = tin.getNext();
                        while (nxt != null && (nxt.getType() == AbstractInsnNode.LABEL
                                || nxt.getType() == AbstractInsnNode.LINE
                                || nxt.getType() == AbstractInsnNode.FRAME)) {
                            nxt = nxt.getNext();
                        }
                        if (nxt instanceof InsnNode dup && dup.getOpcode() == Opcodes.DUP) {
                            newNode = tin;
                            dupNode = dup;
                            break;
                        }
                    }
                }
                if (newNode == null || dupNode == null) {
                    System.err.println("Could not pair NEW/DUP for Random.<init>(J)V in " + mn.name);
                    System.exit(2);
                }
                mn.instructions.remove(newNode);
                mn.instructions.remove(dupNode);
                mn.instructions.set(initCall, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, HELPER, "seededRandom", "(J)Ljava/util/Random;", false
                ));
                randCount++;
            }

            // 2. Rewrite Identifier.parse, String.replaceAll, String.split
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode min) {
                    if (min.getOpcode() == Opcodes.INVOKESTATIC && ID_OWNER.equals(min.owner)
                            && "parse".equals(min.name)
                            && ("(Ljava/lang/String;)" + ID_DESC).equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, "parseId", "(Ljava/lang/String;)" + ID_DESC, false
                        ));
                        idCount++;
                    } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL && "java/lang/String".equals(min.owner)
                            && "replaceAll".equals(min.name)
                            && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, "replaceAll",
                            "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false
                        ));
                        rxCount++;
                    } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL && "java/lang/String".equals(min.owner)
                            && "split".equals(min.name)
                            && "(Ljava/lang/String;)[Ljava/lang/String;".equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, "split",
                            "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", false
                        ));
                        rxCount++;
                    }
                }
                n = next;
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED rand=" + randCount + " id=" + idCount + " rx=" + rxCount);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}{ext}"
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
        cands = sorted(
            p for p in (root / artifact).rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def compile_tools(td_path: Path, javac: str, cp: str) -> bytes:
    # 1. Compile runtime helper class (--release 21, zero external deps in output)
    rt_src = td_path / "rt_src"
    rt_out = td_path / "rt_out"
    (rt_src / "net/minecraft/resources").mkdir(parents=True)
    (rt_src / "net/joefoxe/hexerei/data/books").mkdir(parents=True)
    rt_out.mkdir()
    id_stub = rt_src / "net/minecraft/resources/Identifier.java"
    helper_java = rt_src / "net/joefoxe/hexerei/data/books/OalgoPageDrawingFast.java"
    id_stub.write_text(ID_STUB_SRC, encoding="utf-8")
    helper_java.write_text(HELPER_RUNTIME_SRC, encoding="utf-8")
    r1 = subprocess.run(
        [javac, "--release", "21", "-d", str(rt_out), str(id_stub), str(helper_java)],
        capture_output=True, text=True,
    )
    if r1.returncode != 0:
        raise RuntimeError(f"javac runtime helper failed:\n{r1.stderr}")
    helper_bytes = (rt_out / HELPER_CLASS).read_bytes()

    # 2. Compile ASM patcher
    p_src = td_path / "PatchHexereiPageDrawing.java"
    p_src.write_text(JAVA_PATCHER, encoding="utf-8")
    r2 = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(p_src)], capture_output=True, text=True)
    if r2.returncode != 0:
        raise RuntimeError(f"javac patcher failed:\n{r2.stderr}")
    return helper_bytes


def rewrite_jar(jar_path: Path, new_page_bytes: bytes, helper_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    wrote_helper = False
    try:
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename == TARGET_CLASS:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_page_bytes)
                elif info.filename == HELPER_CLASS:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, helper_bytes)
                    wrote_helper = True
                else:
                    data = zorig.read(info.filename)
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                        ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                        ni.compress_type = zipfile.ZIP_STORED
                        zout.writestr(ni, data)
                    else:
                        zout.writestr(info, data)
            if not wrote_helper:
                ni = zipfile.ZipInfo(HELPER_CLASS, date_time=FIXED_ZIP_TIME)
                ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, helper_bytes)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str, helper_bytes: bytes) -> tuple[int, str]:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if TARGET_CLASS not in names:
                return 2, f"ERROR: missing {TARGET_CLASS} in {jar_path}"
            cls_in = zf.read(TARGET_CLASS)
            has_helper = HELPER_CLASS in names
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_f = td_path / "in.class"
    out_f = td_path / "out.class"
    in_f.write_bytes(cls_in)
    if out_f.exists():
        out_f.unlink()
    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchHexereiPageDrawing", mode, str(in_f)]
    if mode == "apply":
        cmd.append(str(out_f))
    res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (res.stdout or res.stderr).strip()
    if mode == "check":
        if res.returncode == 0 and not has_helper:
            return 1, "UNPATCHED missing helper class"
        return res.returncode, msg
    if res.returncode != 0:
        return res.returncode, msg
    new_b = out_f.read_bytes()
    if new_b != cls_in or not has_helper:
        rewrite_jar(jar_path, new_b, helper_bytes)
        msg = f"{msg}\nWROTE {TARGET_CLASS} + {HELPER_CLASS} -> {jar_path}"
    return 0, msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str, helper_bytes: bytes) -> int:
    w1, w2, bad = td_path / "t1.jar", td_path / "t2.jar", td_path / "neg.jar"
    shutil.copy2(jar_path, w1)
    shutil.copy2(jar_path, w2)
    with zipfile.ZipFile(bad, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad, "check", td_path, java, cp, helper_bytes)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"
    rc_before, _ = run_mode(w1, "check", td_path, java, cp, helper_bytes)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"
    rc_a1, _ = run_mode(w1, "apply", td_path, java, cp, helper_bytes)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(w1)
    rc_after, msg_after = run_mode(w1, "check", td_path, java, cp, helper_bytes)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"
    rc_a2, _ = run_mode(w1, "apply", td_path, java, cp, helper_bytes)
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM failed"
    rc_det, _ = run_mode(w2, "apply", td_path, java, cp, helper_bytes)
    assert rc_det == 0 and sha256_file(w2) == h1, "DET failed"
    with zipfile.ZipFile(w1, "r") as zf:
        assert zf.testzip() is None, "testzip failed"
        bad_jij = [
            i.filename for i in zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        assert not bad_jij, f"JIJ not STORED: {bad_jij}"
    print(
        f"SELF_TEST[hexerei] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 sha256={h1}"
    )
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
    javac, java, cp = find_jdk_tool("javac"), find_jdk_tool("java"), os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="hex_pd_") as td:
        td_path = Path(td)
        helper_bytes = compile_tools(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp, helper_bytes)
        rc, msg = run_mode(args.jar, "apply" if args.apply else "check", td_path, java, cp, helper_bytes)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
