#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing PointBlank scopes on MC 26.4 Vulkan no-stencil (#3346).

Root cause:
- On NeoForge 26.4.0.32-beta, `oalgocraft-core`'s `ConfigureMainRenderTargetEventMixin` suppresses
  `ConfigureMainRenderTargetEvent.enableStencil()` because vanilla `RenderPassLayouts` hardcode
  `D32_FLOAT`, so `mainRenderTarget.getDepthTexture().getFormat().hasStencilAspect()` is `false`.
- `com/vicmatskiv/pointblank/Config.isPipFallbackRequired()` only checked `!pipScopesEnabled ||
  pipFallbackModDetected`, so it returned `false` even without a stencil buffer — leaving PointBlank
  PiP scopes (L96, ACOG, AUG, Javelin, StarScope, Precision) trying to use `StencilState` on a
  stencil-less `D32_FLOAT` render target instead of PointBlank's built-in non-stencil fullscreen
  2D scope overlay.
- `com/vicmatskiv/pointblank/client/render/StencilState.toDepthStencilState(CompareOp, boolean)`
  unconditionally attached a `StencilTest` to `DepthStencilState` even when `hasStencilAspect()`
  is `false`.

Fix (100% no-op if NeoForge enables stencil on MainTarget in a future update):
1. `StencilState`: add `public static boolean oalgo$hasMainTargetStencil()Z` checking
   `Minecraft.getInstance().gameRenderer.mainRenderTarget().getDepthTexture().getFormat().hasStencilAspect()`.
2. `StencilState.toDepthStencilState(CompareOp, boolean)`: if `!oalgo$hasMainTargetStencil()`,
   return `new DepthStencilState(compareOp, depthWrite)` (without `StencilTest`).
3. `Config.isPipFallbackRequired()`: if `!StencilState.oalgo$hasMainTargetStencil()`, return `true`
   so all PiP scopes automatically use PointBlank's clean non-stencil fullscreen 2D scope overlay.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` + explicit `F_FULL`
`FrameNode`s). Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\pointblank-neoforge-26.4-2.2.0.jar")
STENCIL_CLASS = "com/vicmatskiv/pointblank/client/render/StencilState.class"
CONFIG_CLASS = "com/vicmatskiv/pointblank/Config.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchPointBlankScopes {
    private static final String STENCIL_OWNER = "com/vicmatskiv/pointblank/client/render/StencilState";
    private static final String CONFIG_OWNER = "com/vicmatskiv/pointblank/Config";
    private static final String COMPARE_OP = "com/mojang/renderpearl/api/pipeline/CompareOp";
    private static final String DEPTH_STENCIL = "com/mojang/renderpearl/api/pipeline/DepthStencilState";
    private static final String HELPER_NAME = "oalgo$hasMainTargetStencil";
    private static final String TO_DSS_DESC = "(L" + COMPARE_OP + ";Z)L" + DEPTH_STENCIL + ";";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean callsHelper(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && STENCIL_OWNER.equals(m.owner)
                    && HELPER_NAME.equals(m.name)
                    && "()Z".equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildHasStencilHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            HELPER_NAME,
            "()Z",
            null,
            null
        );
        InsnList il = mn.instructions;
        LabelNode retFalse = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gameRenderer",
            "Lnet/minecraft/client/renderer/GameRenderer;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/GameRenderer",
            "mainRenderTarget", "()Lcom/mojang/blaze3d/pipeline/RenderTarget;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/pipeline/RenderTarget",
            "getDepthTexture", "()Lcom/mojang/renderpearl/api/textures/GpuTexture;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/renderpearl/api/textures/GpuTexture",
            "getFormat", "()Lcom/mojang/renderpearl/api/GpuFormat;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/renderpearl/api/GpuFormat",
            "hasStencilAspect", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchPointBlankScopes <check|apply> <stencil.class> <config.class> [stencilOut configOut]");
            System.exit(2);
        }
        String mode = args[0];
        ClassNode stCn = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[1]))).accept(stCn, 0);
        ClassNode cfgCn = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[2]))).accept(cfgCn, 0);

        if (!STENCIL_OWNER.equals(stCn.name) || !CONFIG_OWNER.equals(cfgCn.name)) {
            System.err.println("Unexpected classes: " + stCn.name + ", " + cfgCn.name);
            System.exit(2);
        }

        MethodNode toDss = findMethod(stCn, "toDepthStencilState", TO_DSS_DESC);
        MethodNode pipReq = findMethod(cfgCn, "isPipFallbackRequired", "()Z");
        if (toDss == null || pipReq == null) {
            throw new IllegalStateException("Missing target methods");
        }

        boolean stDone = findMethod(stCn, HELPER_NAME, "()Z") != null && callsHelper(toDss);
        boolean cfgDone = callsHelper(pipReq);
        if ("check".equals(mode)) {
            System.out.println("CHECK stencil=" + stDone + " config=" + cfgDone);
            System.exit((stDone && cfgDone) ? 0 : 1);
        }

        if (!stDone) {
            if (findMethod(stCn, HELPER_NAME, "()Z") == null) {
                stCn.methods.add(buildHasStencilHelper());
            }
            LabelNode cont = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STENCIL_OWNER, HELPER_NAME, "()Z", false));
            ins.add(new JumpInsnNode(Opcodes.IFNE, cont));
            ins.add(new TypeInsnNode(Opcodes.NEW, DEPTH_STENCIL));
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DEPTH_STENCIL, "<init>",
                "(L" + COMPARE_OP + ";Z)V", false));
            ins.add(new InsnNode(Opcodes.ARETURN));
            ins.add(cont);
            ins.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{STENCIL_OWNER, COMPARE_OP, Opcodes.INTEGER}, 0, new Object[]{}));
            toDss.instructions.insert(ins);
        }

        if (!cfgDone) {
            LabelNode cont = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STENCIL_OWNER, HELPER_NAME, "()Z", false));
            ins.add(new JumpInsnNode(Opcodes.IFNE, cont));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new InsnNode(Opcodes.IRETURN));
            ins.add(cont);
            ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            pipReq.instructions.insert(ins);
        }

        ClassWriter stCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        stCn.accept(stCw);
        byte[] stOut = stCw.toByteArray();
        verifyClass(stOut);

        ClassWriter cfgCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cfgCn.accept(cfgCw);
        byte[] cfgOut = cfgCw.toByteArray();
        verifyClass(cfgOut);

        Files.write(Path.of(args[3]), stOut);
        Files.write(Path.of(args[4]), cfgOut);
        System.out.println("APPLIED stencil_len=" + stOut.length + " config_len=" + cfgOut.length);
    }
}
"""


def find_asm_jars() -> list[Path]:
    candidates: list[Path] = []
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle"))
    for root in [Path(r"C:\oalgocraft\_build"), gradle_home / "caches"]:
        if not root.exists():
            continue
        for pat in ("asm-9.*.jar", "asm-tree-9.*.jar", "asm-analysis-9.*.jar"):
            for p in root.rglob(pat):
                if "sources" not in p.name and "javadoc" not in p.name:
                    candidates.append(p)
    by_prefix: dict[str, Path] = {}
    for p in sorted(candidates):
        prefix = p.name.rsplit("-", 1)[0]
        by_prefix[prefix] = p
    required = ["asm", "asm-tree", "asm-analysis"]
    missing = [r for r in required if r not in by_prefix]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x jars: {missing}")
    return [by_prefix[r] for r in required]


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> str:
    src = tmp_dir / "PatchPointBlankScopes.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "replace"))
    return cp + os.pathsep + str(tmp_dir)


def run_helper(cp: str, mode: str, st_in: Path, cfg_in: Path, st_out: Path | None = None, cfg_out: Path | None = None) -> subprocess.CompletedProcess[bytes]:
    cmd = ["java", "-cp", cp, "PatchPointBlankScopes", mode, str(st_in), str(cfg_in)]
    if st_out and cfg_out:
        cmd.extend([str(st_out), str(cfg_out)])
    return subprocess.run(cmd, capture_output=True)


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            new_info.external_attr = info.external_attr
            if info.filename in replacements:
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, replacements[info.filename])
            else:
                new_info.compress_type = info.compress_type
                zout.writestr(new_info, zin.read(info.filename))
    os.replace(tmp_jar, jar_path)


def check_jar(jar_path: Path, cp: str, tmp_dir: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        st_p = tmp_dir / "st_chk.class"
        cfg_p = tmp_dir / "cfg_chk.class"
        st_p.write_bytes(zf.read(STENCIL_CLASS))
        cfg_p.write_bytes(zf.read(CONFIG_CLASS))
    return run_helper(cp, "check", st_p, cfg_p).returncode == 0


def apply_jar(jar_path: Path, cp: str, tmp_dir: Path) -> bool:
    if check_jar(jar_path, cp, tmp_dir):
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        st_in = tmp_dir / "st_in.class"
        cfg_in = tmp_dir / "cfg_in.class"
        st_in.write_bytes(zf.read(STENCIL_CLASS))
        cfg_in.write_bytes(zf.read(CONFIG_CLASS))
    st_out = tmp_dir / "st_out.class"
    cfg_out = tmp_dir / "cfg_out.class"
    res = run_helper(cp, "apply", st_in, cfg_in, st_out, cfg_out)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "replace") + res.stdout.decode("utf-8", "replace"))
    rewrite_jar(jar_path, {
        STENCIL_CLASS: st_out.read_bytes(),
        CONFIG_CLASS: cfg_out.read_bytes(),
    })
    return True


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def self_test(jar_path: Path, cp: str) -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        apply_jar(a, cp, tmp)
        sha_a1 = sha256_file(a)
        changed_second = apply_jar(a, cp, tmp)
        sha_a2 = sha256_file(a)
        idem = (not changed_second) and (sha_a1 == sha_a2) and check_jar(a, cp, tmp)

        apply_jar(b, cp, tmp)
        sha_b = sha256_file(b)
        det = (sha_a1 == sha_b)

        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()

        bad_cls = tmp / "bad.class"
        bad_cls.write_bytes(b"not a class")
        neg = run_helper(cp, "check", bad_cls, bad_cls).returncode != 0

        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={sha_a1}")
        if not (idem and det and neg and tz is None):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    asm_jars = find_asm_jars()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cp = compile_helper(tmp, asm_jars)
        if args.self_test:
            self_test(args.jar, cp)
            return 0
        if args.check:
            ok = check_jar(args.jar, cp, tmp)
            print(f"CHECK={'PATCHED' if ok else 'UNPATCHED'} jar={args.jar}")
            return 0 if ok else 1
        changed = apply_jar(args.jar, cp, tmp)
        print(f"APPLY changed={changed} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
