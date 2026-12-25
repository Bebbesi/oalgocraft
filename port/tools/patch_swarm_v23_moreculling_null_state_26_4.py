#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for MoreCulling CullingUtils.shouldDrawFace NPE (#3850).

Fixes P0 `kay` client crash:
- `ca.fxco.moreculling.utils.CullingUtils.shouldDrawFace` line 98 immediately casts
  `second` (`aload_2`) to `MoreStateCulling` and invokes `moreculling$cantCullAgainst`,
  throwing `NullPointerException` when a neighbor `BlockState` is `null`.

Fix (OW2 ASM 9.x, EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames):
- Prepends `if (first == null || second == null) return true;` at method entry so
  missing/null states fail safe (render the face) instead of crashing the client.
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

from jar_tools import find_asm_paths as find_asm_jars, find_java_tool as find_jdk_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\moreculling-neoforge-26.4-1.10.0-beta.1.jar")
TARGET_CLASS = "ca/fxco/moreculling/utils/CullingUtils.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMoreCullingNullState {
    private static final String TARGET_NAME = "shouldDrawFace";
    private static final String TARGET_DESC =
        "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z";

    private static boolean isPatched(MethodNode mn) {
        AbstractInsnNode n = mn.instructions.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        if (!(n instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != 1) return false;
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
            throw new IllegalStateException("Missing CullingUtils.shouldDrawFace");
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
            InsnList guard = new InsnList();
            LabelNode lRetTrue = new LabelNode();
            LabelNode lProceed = new LabelNode();
            // if (first == null || second == null) return true;
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lRetTrue));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lProceed));
            guard.add(lRetTrue);
            guard.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                "net/minecraft/world/level/BlockGetter",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/Direction"
            }, 0, new Object[0]));
            guard.add(new InsnNode(Opcodes.ICONST_1));
            guard.add(new InsnNode(Opcodes.IRETURN));
            guard.add(lProceed);
            guard.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                "net/minecraft/world/level/BlockGetter",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/Direction"
            }, 0, new Object[0]));
            target.instructions.insert(guard);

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


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td: Path, javac: str, cp: str) -> None:
    src = td / "PatchMoreCullingNullState.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")


def run_helper(td: Path, java: str, cp: str, mode: str, inp: Path, out: Path | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchMoreCullingNullState", mode, str(inp)]
    if out is not None:
        cmd.append(str(out))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def jvm_verify(td: Path, java: str, jar_path: Path, patched_bytes: bytes) -> None:
    ov_cls = td / "ov" / TARGET_CLASS
    ov_cls.parent.mkdir(parents=True, exist_ok=True)
    ov_cls.write_bytes(patched_bytes)
    cp_parts = [str(td), str(td / "ov"), str(jar_path)]
    mc_jar = Path(r"C:\oalgocraft\_cache\minecraft-dev-mcp\jars\minecraft_client.26.4.jar")
    if mc_jar.is_file():
        cp_parts.append(str(mc_jar))
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        cp_parts.extend(str(p) for p in lib_root.rglob("*.jar"))
    harness = td / "VerifyMoreCulling.java"
    harness.write_text(
        """
import java.lang.reflect.Method;
public class VerifyMoreCulling {
    public static void main(String[] args) throws Exception {
        Class<?> c = Class.forName("ca.fxco.moreculling.utils.CullingUtils", false, VerifyMoreCulling.class.getClassLoader());
        int n = c.getDeclaredMethods().length;
        Class<?> bg = Class.forName("net.minecraft.world.level.BlockGetter", false, VerifyMoreCulling.class.getClassLoader());
        Class<?> bs = Class.forName("net.minecraft.world.level.block.state.BlockState", false, VerifyMoreCulling.class.getClassLoader());
        Class<?> bp = Class.forName("net.minecraft.core.BlockPos", false, VerifyMoreCulling.class.getClassLoader());
        Class<?> dir = Class.forName("net.minecraft.core.Direction", false, VerifyMoreCulling.class.getClassLoader());
        Method m = c.getDeclaredMethod("shouldDrawFace", bg, bs, bs, bp, bp, dir);
        m.setAccessible(true);
        boolean r1 = (Boolean) m.invoke(null, null, null, null, null, null, null);
        if (!r1) throw new AssertionError("Expected true for null states");
        System.out.println("JVM_VERIFY_OK methods=" + n + " nullGuard=" + r1);
    }
}
""",
        encoding="utf-8",
    )
    javac = find_jdk_tool("javac")
    rc = subprocess.run([javac, "-d", str(td), str(harness)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rc.returncode != 0:
        raise RuntimeError(f"harness javac failed:\n{rc.stdout}\n{rc.stderr}")
    argfile = td / "verify.args"
    argfile.write_text("-Xverify:all\n-cp\n" + os.pathsep.join(cp_parts) + "\nVerifyMoreCulling\n", encoding="utf-8")
    rv = subprocess.run([java, f"@{argfile}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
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
        with zipfile.ZipFile(c1, "r") as z:
            raw = z.read(TARGET_CLASS)
        inp, out1, out2, out_det = td / "in.class", td / "out1.class", td / "out2.class", td / "out_det.class"
        inp.write_bytes(raw)
        r0 = run_helper(td, java, cp, "check", inp)
        r1 = run_helper(td, java, cp, "apply", inp, out1)
        if r1.returncode != 0:
            raise RuntimeError(f"apply pass1 failed: {r1.stdout} {r1.stderr}")
        rewrite_jar(c1, TARGET_CLASS, out1.read_bytes())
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
    with zipfile.ZipFile(args.jar, "r") as z:
        raw = z.read(TARGET_CLASS)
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
            rewrite_jar(args.jar, TARGET_CLASS, nb)
            with zipfile.ZipFile(args.jar, "r") as z:
                assert z.testzip() is None
        jvm_verify(td, java, args.jar, nb)
        print(f"SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
