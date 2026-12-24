#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Sodium Extra MixinLevelLightEngine zero-alloc (#2877).

Eliminates `1,687.5 MiB / 60s` `CallbackInfo` allocation on `Worker-Main` measured in `mega_tech_after` JFR:
- `me.flashyreese.mods.sodiumextra.mixin.light_updates.MixinLevelLightEngine` used
  `@Inject(method = "checkBlock", at = @At("HEAD"), cancellable = true)` and
  `@Inject(method = "runLightUpdates", at = @At("RETURN"), cancellable = true)`, allocating a
  `CallbackInfo` on every single light update (`LevelLightEngine.checkBlock`) and a
  `CallbackInfoReturnable` + `Integer.valueOf(0)` on `runLightUpdates`.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Converts `checkBlock` to MixinExtras `@WrapWithCondition` on
  `Lnet/minecraft/world/level/lighting/LightEngine;checkBlock(Lnet/minecraft/core/BlockPos;)V`:
      private boolean oalgo$shouldCheckBlock(LightEngine engine, BlockPos pos) {
          return SodiumExtraClientMod.options().renderSettings.lightUpdates;
      }
- Converts `doLightUpdates` to MixinExtras `@ModifyReturnValue(method = "runLightUpdates", at = @At("RETURN"))`:
      private int oalgo$modifyLightUpdates(int original) {
          return SodiumExtraClientMod.options().renderSettings.lightUpdates ? original : 0;
      }
- Zero `CallbackInfo`, zero `CallbackInfoReturnable`, zero boxing!
- Rewrites inside nested Jar-in-Jar `META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar`
  of `Sodium-Suite-26.4.jar`, preserving `ZIP_STORED` and prior PRs #477 + #487.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Sodium-Suite-26.4.jar")
INNER_JAR_ENTRY = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"
TARGET_CLASS = "me/flashyreese/mods/sodiumextra/mixin/light_updates/MixinLevelLightEngine.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchSodiumExtraLightEngine {
    private static final String OWNER = "me/flashyreese/mods/sodiumextra/mixin/light_updates/MixinLevelLightEngine";
    private static final String CLIENT_MOD = "me/flashyreese/mods/sodiumextra/client/SodiumExtraClientMod";
    private static final String GAME_OPTS = "me/flashyreese/mods/sodiumextra/client/config/SodiumExtraGameOptions";
    private static final String RENDER_SETTINGS =
        "me/flashyreese/mods/sodiumextra/client/config/SodiumExtraGameOptions$RenderSettings";

    private static final String M_CHECK = "oalgo$shouldCheckBlock";
    private static final String M_CHECK_DESC =
        "(Lnet/minecraft/world/level/lighting/LightEngine;Lnet/minecraft/core/BlockPos;)Z";
    private static final String M_RUN = "oalgo$modifyLightUpdates";
    private static final String M_RUN_DESC = "(I)I";

    private static final String ANN_WRAP_COND = "Lcom/llamalad7/mixinextras/injector/v2/WrapWithCondition;";
    private static final String ANN_MOD_RET = "Lcom/llamalad7/mixinextras/injector/ModifyReturnValue;";
    private static final String ANN_AT = "Lorg/spongepowered/asm/mixin/injection/At;";

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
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

    private static MethodNode buildCheckBlockMethod() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, M_CHECK, M_CHECK_DESC, null, null);
        AnnotationNode atAnn = new AnnotationNode(ANN_AT);
        atAnn.values = Arrays.asList(
            "value", "INVOKE",
            "target", "Lnet/minecraft/world/level/lighting/LightEngine;checkBlock(Lnet/minecraft/core/BlockPos;)V"
        );
        AnnotationNode wrapAnn = new AnnotationNode(ANN_WRAP_COND);
        wrapAnn.values = Arrays.asList(
            "method", Collections.singletonList("checkBlock"),
            "at", Collections.singletonList(atAnn)
        );
        mn.visibleAnnotations = new ArrayList<>();
        mn.visibleAnnotations.add(wrapAnn);

        InsnList insns = mn.instructions;
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_MOD, "options", "()L" + GAME_OPTS + ";", false));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, GAME_OPTS, "renderSettings", "L" + RENDER_SETTINGS + ";"));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, RENDER_SETTINGS, "lightUpdates", "Z"));
        insns.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static MethodNode buildModifyLightUpdatesMethod() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, M_RUN, M_RUN_DESC, null, null);
        AnnotationNode atAnn = new AnnotationNode(ANN_AT);
        atAnn.values = Arrays.asList("value", "RETURN");
        AnnotationNode modAnn = new AnnotationNode(ANN_MOD_RET);
        modAnn.values = Arrays.asList(
            "method", Collections.singletonList("runLightUpdates"),
            "at", Collections.singletonList(atAnn)
        );
        mn.visibleAnnotations = new ArrayList<>();
        mn.visibleAnnotations.add(modAnn);

        LabelNode lZero = new LabelNode();
        InsnList insns = mn.instructions;
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_MOD, "options", "()L" + GAME_OPTS + ";", false));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, GAME_OPTS, "renderSettings", "L" + RENDER_SETTINGS + ";"));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, RENDER_SETTINGS, "lightUpdates", "Z"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new InsnNode(Opcodes.IRETURN));
        insns.add(lZero);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        if ("verify".equals(mode)) {
            verifyClassBytes(raw);
            System.out.println("VERIFY_OK");
            System.exit(0);
        }

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        boolean alreadyPatched = hasMethod(cn, M_CHECK, M_CHECK_DESC) && hasMethod(cn, M_RUN, M_RUN_DESC);
        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            } else {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
        }

        if ("apply".equals(mode)) {
            Path outPath = Paths.get(args[2]);
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }

            boolean removedCheck = cn.methods.removeIf(
                m -> "checkBlock".equals(m.name)
                    && "(Lnet/minecraft/core/BlockPos;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V".equals(m.desc)
            );
            boolean removedRun = cn.methods.removeIf(
                m -> "doLightUpdates".equals(m.name)
                    && "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V".equals(m.desc)
            );
            if (!removedCheck || !removedRun) {
                System.err.println("Anchor mismatch: removedCheck=" + removedCheck + " removedRun=" + removedRun);
                System.exit(2);
            }

            cn.methods.add(buildCheckBlockMethod());
            cn.methods.add(buildModifyLightUpdatesMethod());

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            verifyClassBytes(outBytes);
            Files.write(outPath, outBytes);
            System.out.println("PATCHED MixinLevelLightEngine (zero-alloc @WrapWithCondition + @ModifyReturnValue)");
            System.exit(0);
        }

        System.exit(2);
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


def read_target_class(outer_jar: Path) -> tuple[bytes, bytes]:
    with zipfile.ZipFile(outer_jar, "r") as zout:
        if INNER_JAR_ENTRY not in zout.namelist():
            raise KeyError(f"Missing inner jar {INNER_JAR_ENTRY}")
        inner_bytes = zout.read(INNER_JAR_ENTRY)
    with zipfile.ZipFile(io.BytesIO(inner_bytes), "r") as zin:
        if TARGET_CLASS not in zin.namelist():
            raise KeyError(f"Missing {TARGET_CLASS} inside {INNER_JAR_ENTRY}")
        cls_bytes = zin.read(TARGET_CLASS)
    return inner_bytes, cls_bytes


def rewrite_inner_and_outer_jar(outer_jar: Path, inner_bytes: bytes, new_cls_bytes: bytes) -> None:
    inner_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(inner_bytes), "r") as zin, zipfile.ZipFile(inner_buf, "w") as znew:
        for info in zin.infolist():
            if info.filename == TARGET_CLASS:
                ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                ni.compress_type = zipfile.ZIP_DEFLATED
                znew.writestr(ni, new_cls_bytes)
            else:
                znew.writestr(info, zin.read(info.filename))
    new_inner_bytes = inner_buf.getvalue()

    tmp_path = outer_jar.with_suffix(outer_jar.suffix + ".tmp")
    try:
        with zipfile.ZipFile(outer_jar, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename == INNER_JAR_ENTRY:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = info.compress_type
                    zout.writestr(ni, new_inner_bytes)
                else:
                    zout.writestr(info, zorig.read(info.filename))
        os.replace(tmp_path, outer_jar)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchSodiumExtraLightEngine.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    try:
        inner_bytes, cls_bytes = read_target_class(jar_path)
    except (KeyError, zipfile.BadZipFile) as exc:
        return 2, f"ERROR: {exc}"

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    if out_file.exists():
        out_file.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSodiumExtraLightEngine", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_inner_and_outer_jar(jar_path, inner_bytes, new_bytes)
            msg = f"{msg}\nWROTE {TARGET_CLASS} -> {jar_path}!{INNER_JAR_ENTRY}"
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

    with zipfile.ZipFile(work1, "r") as zout:
        assert zout.testzip() is None, "Outer JAR testzip failed"
        info = zout.getinfo(INNER_JAR_ENTRY)
        assert info.compress_type == zipfile.ZIP_STORED, f"Inner JAR not ZIP_STORED: {info.compress_type}"
        inner_data = zout.read(INNER_JAR_ENTRY)
    with zipfile.ZipFile(io.BytesIO(inner_data), "r") as zin:
        assert zin.testzip() is None, "Inner JAR testzip failed"
        patched_cls = zin.read(TARGET_CLASS)

    v_file = td_path / "verify.class"
    v_file.write_bytes(patched_cls)
    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSodiumExtraLightEngine", "verify", str(v_file)],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK ZIP=OK(testzip=None,STORED) VERIFY=OK sha256={h1}")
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

    with tempfile.TemporaryDirectory(prefix="se_light_zeroalloc_") as td:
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
