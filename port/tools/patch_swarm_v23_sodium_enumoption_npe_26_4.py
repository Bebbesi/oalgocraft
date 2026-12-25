#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Sodium EnumOption.isValueAllowed NPE (#3850).

Fixes P0 `kay` client crash (`crash-2026-12-25_00.16.47`):
- `net.caffeinemc.mods.sodium.client.config.structure.EnumOption.isValueAllowed`
  (inside `META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar`
  within `Sodium-Suite-26.4.jar`) calls `this.allowedValues.get(this.state).contains(value)`
  with no null checks.

Fix (OW2 ASM 9.x, EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames):
- Returns `false` if `value == null`, `this.allowedValues == null`, or
  `this.allowedValues.get(this.state) == null`.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths as find_asm_jars, find_java_tool as find_jdk_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Sodium-Suite-26.4.jar")
INNER_JAR = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"
TARGET_CLASS = "net/caffeinemc/mods/sodium/client/config/structure/EnumOption.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSodiumEnumOptionNpe {
    private static final String OWNER = "net/caffeinemc/mods/sodium/client/config/structure/EnumOption";
    private static final String TARGET_NAME = "isValueAllowed";
    private static final String TARGET_DESC = "(Ljava/lang/Enum;)Z";

    private static boolean isPatched(MethodNode mn) {
        AbstractInsnNode n = mn.instructions.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        if (!(n instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 1) return false;
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL;
    }

    private static void verifyBytecode(byte[] classBytes) throws Exception {
        ClassReader cr = new ClassReader(classBytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        cr.accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing EnumOption.isValueAllowed");
        }
        boolean done = isPatched(target);
        if ("check".equals(mode)) {
            System.out.println(done ? "PATCHED" : "UNPATCHED");
            System.exit(done ? 0 : 1);
        }
        if ("apply".equals(mode)) {
            if (done) {
                Files.write(outPath, raw);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }
            target.instructions.clear();
            target.tryCatchBlocks.clear();
            if (target.localVariables != null) target.localVariables.clear();

            InsnList il = target.instructions;
            LabelNode lRetFalse = new LabelNode();
            LabelNode lCheckSet = new LabelNode();

            // if (value == null || this.allowedValues == null) return false;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "allowedValues", "Lnet/caffeinemc/mods/sodium/client/config/value/DependentValue;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
            // Set<?> allowed = (Set<?>) this.allowedValues.get(this.state);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "allowedValues", "Lnet/caffeinemc/mods/sodium/client/config/value/DependentValue;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "state", "Lnet/caffeinemc/mods/sodium/client/config/structure/Config;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/caffeinemc/mods/sodium/client/config/value/DependentValue", "get", "(Lnet/caffeinemc/mods/sodium/client/config/structure/Config;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // if (allowed != null) return allowed.contains(value);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckSet));

            il.add(lRetFalse);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{OWNER, "java/lang/Enum"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lCheckSet);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{OWNER, "java/lang/Enum", "java/util/Set"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytecode(out);
            Files.write(outPath, out);
            System.out.println("PATCHED");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_inner_class(outer_jar: Path) -> bytes:
    with zipfile.ZipFile(outer_jar, "r") as z:
        with zipfile.ZipFile(io.BytesIO(z.read(INNER_JAR)), "r") as iz:
            return iz.read(TARGET_CLASS)


def rewrite_outer_jar(outer_jar: Path, new_class_bytes: bytes) -> None:
    with zipfile.ZipFile(outer_jar, "r") as z:
        inner_raw = z.read(INNER_JAR)
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(inner_raw), "r") as izin, zipfile.ZipFile(buf, "w") as izout:
        for info in izin.infolist():
            if info.filename == TARGET_CLASS:
                ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                ni.compress_type = zipfile.ZIP_DEFLATED
                izout.writestr(ni, new_class_bytes)
            else:
                izout.writestr(info, izin.read(info.filename))
    new_inner = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(new_inner), "r") as chk:
        assert chk.testzip() is None, "corrupt inner jar"

    tmp = outer_jar.with_suffix(outer_jar.suffix + ".tmp")
    try:
        with zipfile.ZipFile(outer_jar, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                if info.filename == INNER_JAR:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_STORED
                    zout.writestr(ni, new_inner)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp, outer_jar)
    finally:
        if tmp.exists():
            tmp.unlink()


def compile_helper(td: Path, javac: str, cp: str) -> None:
    src = td / "PatchSodiumEnumOptionNpe.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")


def run_helper(td: Path, java: str, cp: str, mode: str, inp: Path, out: Path | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchSodiumEnumOptionNpe", mode, str(inp)]
    if out is not None:
        cmd.append(str(out))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def jvm_verify(td: Path, java: str, outer_jar: Path, patched_bytes: bytes) -> None:
    inner_file = td / "sodium_inner.jar"
    with zipfile.ZipFile(outer_jar, "r") as z:
        inner_file.write_bytes(z.read(INNER_JAR))
    ov_cls = td / "ov" / TARGET_CLASS
    ov_cls.parent.mkdir(parents=True, exist_ok=True)
    ov_cls.write_bytes(patched_bytes)
    cp_parts = [str(td), str(td / "ov"), str(inner_file), str(outer_jar)]
    mc_jar = Path(r"C:\oalgocraft\_cache\minecraft-dev-mcp\jars\minecraft_client.26.4.jar")
    if mc_jar.is_file():
        cp_parts.append(str(mc_jar))
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        cp_parts.extend(str(p) for p in lib_root.rglob("*.jar"))
    harness = td / "VerifySodiumEnumOption.java"
    harness.write_text(
        """
import java.lang.annotation.RetentionPolicy;
import java.lang.reflect.*;
import java.util.Set;
import net.caffeinemc.mods.sodium.client.config.structure.Config;
import net.caffeinemc.mods.sodium.client.config.structure.EnumOption;
import net.caffeinemc.mods.sodium.client.config.value.DependentValue;
public class VerifySodiumEnumOption {
    private static EnumOption<RetentionPolicy> makeOpt(DependentValue<Set<RetentionPolicy>> dv) throws Exception {
        Class<?> u = Class.forName("sun.misc.Unsafe");
        Field f = u.getDeclaredField("theUnsafe");
        f.setAccessible(true);
        Object unsafe = f.get(null);
        @SuppressWarnings("unchecked")
        EnumOption<RetentionPolicy> opt = (EnumOption<RetentionPolicy>) u.getMethod("allocateInstance", Class.class).invoke(unsafe, EnumOption.class);
        Field av = EnumOption.class.getDeclaredField("allowedValues");
        av.setAccessible(true);
        av.set(opt, dv);
        return opt;
    }
    public static void main(String[] args) throws Exception {
        Class<?> c = EnumOption.class;
        int n = c.getDeclaredMethods().length;
        EnumOption<RetentionPolicy> nullDv = makeOpt(null);
        EnumOption<RetentionPolicy> nullSet = makeOpt((Config cfg) -> null);
        EnumOption<RetentionPolicy> realSet = makeOpt((Config cfg) -> Set.of(RetentionPolicy.RUNTIME));
        if (nullDv.isValueAllowed(RetentionPolicy.RUNTIME)) throw new AssertionError("nullDv");
        if (nullSet.isValueAllowed(RetentionPolicy.RUNTIME)) throw new AssertionError("nullSet");
        if (realSet.isValueAllowed(null)) throw new AssertionError("nullVal");
        if (!realSet.isValueAllowed(RetentionPolicy.RUNTIME)) throw new AssertionError("allowed");
        if (realSet.isValueAllowed(RetentionPolicy.CLASS)) throw new AssertionError("disallowed");
        System.out.println("JVM_VERIFY_OK methods=" + n + " nullDv=false nullSet=false nullVal=false allowed=true disallowed=false");
    }
}
""",
        encoding="utf-8",
    )
    javac = find_jdk_tool("javac")
    cp_str = os.pathsep.join(cp_parts)
    jarg = td / "javac.args"
    jarg.write_text("-cp\n" + cp_str + "\n-d\n" + str(td) + "\n" + str(harness) + "\n", encoding="utf-8")
    rc = subprocess.run([javac, f"@{jarg}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rc.returncode != 0:
        raise RuntimeError(f"harness javac failed:\n{rc.stdout}\n{rc.stderr}")
    varg = td / "verify.args"
    varg.write_text("-Xverify:all\n-cp\n" + cp_str + "\nVerifySodiumEnumOption\n", encoding="utf-8")
    rv = subprocess.run([java, f"@{varg}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rv.returncode != 0 or "JVM_VERIFY_OK" not in rv.stdout:
        raise RuntimeError(f"JVM verify failed (rc={rv.returncode}):\n{rv.stdout}\n{rv.stderr[:2500]}")
    print(rv.stdout.strip())


def run_self_test(jar_path: Path) -> int:
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        compile_helper(td, javac, cp)
        c1 = td / "pass1.jar"
        shutil.copy2(jar_path, c1)
        raw = read_inner_class(c1)
        inp, out1, out2, out_det = td / "in.class", td / "out1.class", td / "out2.class", td / "out_det.class"
        inp.write_bytes(raw)
        r0 = run_helper(td, java, cp, "check", inp)
        r1 = run_helper(td, java, cp, "apply", inp, out1)
        if r1.returncode != 0:
            raise RuntimeError(f"apply pass1 failed: {r1.stdout} {r1.stderr}")
        rewrite_outer_jar(c1, out1.read_bytes())
        with zipfile.ZipFile(c1, "r") as z:
            assert z.testzip() is None
        rc = run_helper(td, java, cp, "check", out1)
        r2 = run_helper(td, java, cp, "apply", out1, out2)
        rd = run_helper(td, java, cp, "apply", inp, out_det)
        idem = out1.read_bytes() == out2.read_bytes()
        det = out1.read_bytes() == out_det.read_bytes()
        bad = td / "bad.class"
        bad.write_bytes(b"\xca\xfe\xba\xbe\x00\x00\x00\x41\x00\x01\x00")
        neg = run_helper(td, java, cp, "check", bad).returncode != 0
        jvm_verify(td, java, c1, out1.read_bytes())
        print(
            f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) "
            f"r1=({r1.returncode},{r1.stdout.strip()}) "
            f"check=({rc.returncode},{rc.stdout.strip()}) "
            f"r2=({r2.returncode},{r2.stdout.strip()}) "
            f"IDEM={idem} DET={det} NEG={neg} testzip=None"
        )
        return 0 if (rc.returncode == 0 and idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("jar_pos", nargs="?", type=Path, help="Optional positional path to target jar")
    ap.add_argument("--jar", type=Path, default=None)
    args = ap.parse_args()
    args.jar = args.jar or args.jar_pos or DEFAULT_JAR
    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        return run_self_test(args.jar)
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    raw = read_inner_class(args.jar)
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        compile_helper(td, javac, cp)
        inp, out = td / "in.class", td / "out.class"
        inp.write_bytes(raw)
        if args.check:
            r = run_helper(td, java, cp, "check", inp)
            print(r.stdout.strip())
            return r.returncode
        r = run_helper(td, java, cp, "apply", inp, out)
        print(r.stdout.strip())
        if r.returncode != 0:
            print(r.stderr.strip(), file=sys.stderr)
            return r.returncode
        nb = out.read_bytes()
        if nb != raw:
            rewrite_outer_jar(args.jar, nb)
            with zipfile.ZipFile(args.jar, "r") as z:
                assert z.testzip() is None
        jvm_verify(td, java, args.jar, nb)
        print(f"SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
