#!/usr/bin/env python3
"""Skip fbxskins CPU skeletal skinning during Iris shadow passes.

Root cause (fbxskins-1.3.0.jar):
  During Iris shader shadow rendering (`ShadowRenderer.renderShadowPass`), `fbxskins`
  hides the vanilla player mesh (`LivingEntityRendererMixin.fbxskins$hideBody`) and
  submits the full high-poly FBX avatar via `SkinLayer.submit(...)`. `SkinFeatureRenderer`
  then performs full CPU skeletal skinning across `ForkJoinPool.commonPool` (saturating
  all workers and stalling the Render thread on `ForkJoinTask.join()`) solely to cast
  shadows into the shadow map.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  1. `dev/fbxskins/client/mixin/LivingEntityRendererMixin.class`:
     Prepends `if (IrisPbr.isShadowPass()) return;` directly inside `fbxskins$hideBody`
     (no helper method added to the Mixin class) so vanilla `PlayerModel` casts the
     player shadow during Iris shadow passes.
  2. `dev/fbxskins/client/SkinLayer.class`:
     Renames `public void submit(...)` untouched to `private synthetic oalgo$submitImpl(...)`
     and adds a thin `public void submit(...)` wrapper returning immediately when
     `IrisPbr.isShadowPass()` is true, otherwise delegating via `INVOKESPECIAL`.

  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit `FrameNode`s
  (`F_NEW`) and verifies every emitted method with `CheckClassAdapter(cw, true)` and
  `Analyzer<>(new BasicVerifier())`.

Usage:
  python port/tools/patch_fbxskins_shadow_skip_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_fbxskins_shadow_skip_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "fbxskins-1.3.0.jar"
MIXIN_ENTRY = "dev/fbxskins/client/mixin/LivingEntityRendererMixin.class"
LAYER_ENTRY = "dev/fbxskins/client/SkinLayer.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchFbxSkinsShadowSkip {
    static final String IRIS_PBR = "dev/fbxskins/client/IrisPbr";
    static final String MIXIN_OWNER = "dev/fbxskins/client/mixin/LivingEntityRendererMixin";
    static final String HIDE_BODY_NAME = "fbxskins$hideBody";
    static final String ENFORCE_HIDE_NAME = "fbxskins$enforceHiddenBody";
    static final String LIVING_STATE = "net/minecraft/client/renderer/entity/state/LivingEntityRenderState";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    static final String HIDE_BODY_DESC = "(L" + LIVING_STATE + ";ZZZL" + CIR + ";)V";

    static final String LAYER_OWNER = "dev/fbxskins/client/SkinLayer";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String AVATAR_STATE = "net/minecraft/client/renderer/entity/state/AvatarRenderState";
    static final String SUBMIT_NAME = "submit";
    static final String SUBMIT_IMPL_NAME = "oalgo$submitImpl";
    static final String SUBMIT_DESC = "(L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";IL" + AVATAR_STATE + ";FF)V";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("check".equals(mode)) {
            ClassNode mixinCn = readCn(Files.readAllBytes(Path.of(args[1])));
            ClassNode layerCn = readCn(Files.readAllBytes(Path.of(args[2])));
            String ms = inspectMixin(mixinCn);
            String ls = inspectLayer(layerCn);
            if ("PATCHED".equals(ms) && "PATCHED".equals(ls)) {
                System.out.println("PATCHED " + MIXIN_OWNER + " + " + LAYER_OWNER);
                return;
            }
            if ("UNPATCHED".equals(ms) || "UNPATCHED".equals(ls)) {
                if (!("UNPATCHED".equals(ms) || "PATCHED".equals(ms))
                        || !("UNPATCHED".equals(ls) || "PATCHED".equals(ls))) {
                    throw new IllegalStateException("MIXED_STATE mixin=" + ms + " layer=" + ls);
                }
                System.out.println("UNPATCHED mixin=" + ms + " layer=" + ls);
                System.exit(1);
            }
            throw new IllegalStateException("MIXED_STATE mixin=" + ms + " layer=" + ls);
        }
        if ("apply".equals(mode)) {
            ClassNode mixinCn = readCn(Files.readAllBytes(Path.of(args[1])));
            ClassNode layerCn = readCn(Files.readAllBytes(Path.of(args[2])));
            String ms = inspectMixin(mixinCn);
            String ls = inspectLayer(layerCn);
            if ("PATCHED".equals(ms) && "PATCHED".equals(ls)) {
                System.out.println("ALREADY_PATCHED " + MIXIN_OWNER + " + " + LAYER_OWNER);
                return;
            }
            if (!("UNPATCHED".equals(ms) || "PATCHED".equals(ms))
                    || !("UNPATCHED".equals(ls) || "PATCHED".equals(ls))) {
                throw new IllegalStateException("PRECONDITION_FAIL mixin=" + ms + " layer=" + ls);
            }
            if ("UNPATCHED".equals(ms)) {
                patchMixin(mixinCn);
            }
            if ("UNPATCHED".equals(ls)) {
                patchLayer(layerCn);
            }
            byte[] mixinOut = writeAndVerify(mixinCn);
            byte[] layerOut = writeAndVerify(layerCn);
            String ms2 = inspectMixin(readCn(mixinOut));
            String ls2 = inspectLayer(readCn(layerOut));
            if (!"PATCHED".equals(ms2) || !"PATCHED".equals(ls2)) {
                throw new IllegalStateException("POSTCONDITION_FAIL mixin=" + ms2 + " layer=" + ls2);
            }
            Files.write(Path.of(args[3]), mixinOut);
            Files.write(Path.of(args[4]), layerOut);
            System.out.println("PATCHED " + MIXIN_OWNER + " + " + LAYER_OWNER);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode firstRealInsn(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getType() != AbstractInsnNode.LABEL
                    && n.getType() != AbstractInsnNode.LINE
                    && n.getType() != AbstractInsnNode.FRAME) {
                return n;
            }
        }
        return null;
    }

    static boolean startsWithShadowGuard(MethodNode mn) {
        AbstractInsnNode first = firstRealInsn(mn);
        return first instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKESTATIC
            && IRIS_PBR.equals(mi.owner)
            && "isShadowPass".equals(mi.name)
            && "()Z".equals(mi.desc);
    }

    static String inspectMixin(ClassNode cn) {
        if (!MIXIN_OWNER.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS " + cn.name);
        }
        MethodNode mn = findMethod(cn, HIDE_BODY_NAME, HIDE_BODY_DESC);
        if (mn == null) return "MISSING_HIDE_BODY";
        if (findMethod(cn, "oalgo$hideBodyImpl", HIDE_BODY_DESC) != null) return "UNEXPECTED_HELPER";
        MethodNode enf = findMethod(cn, ENFORCE_HIDE_NAME, HIDE_BODY_DESC);
        boolean hideOk = startsWithShadowGuard(mn);
        boolean enfOk = (enf == null) || startsWithShadowGuard(enf);
        return (hideOk && enfOk) ? "PATCHED" : "UNPATCHED";
    }

    static String inspectLayer(ClassNode cn) {
        if (!LAYER_OWNER.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS " + cn.name);
        }
        MethodNode sub = findMethod(cn, SUBMIT_NAME, SUBMIT_DESC);
        MethodNode impl = findMethod(cn, SUBMIT_IMPL_NAME, SUBMIT_DESC);
        if (sub == null) return "MISSING_SUBMIT";
        if (impl == null) return "UNPATCHED";
        int expectedImplAccess = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        boolean implOk = (impl.access & expectedImplAccess) == expectedImplAccess
            && (impl.access & Opcodes.ACC_STATIC) == 0
            && (impl.access & Opcodes.ACC_PUBLIC) == 0;
        boolean callsImpl = false;
        for (AbstractInsnNode n = sub.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && LAYER_OWNER.equals(mi.owner)
                    && SUBMIT_IMPL_NAME.equals(mi.name)
                    && SUBMIT_DESC.equals(mi.desc)) {
                callsImpl = true;
                break;
            }
        }
        if (implOk && startsWithShadowGuard(sub) && callsImpl) return "PATCHED";
        return "MIXED(implOk=" + implOk + ",guard=" + startsWithShadowGuard(sub) + ",callsImpl=" + callsImpl + ")";
    }

    static void prependShadowGuard(MethodNode mn) {
        if (startsWithShadowGuard(mn)) return;
        InsnList prefix = new InsnList();
        LabelNode lOrig = new LabelNode();
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRIS_PBR, "isShadowPass", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lOrig));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lOrig);
        prefix.add(new FrameNode(
            Opcodes.F_NEW,
            6,
            new Object[] { MIXIN_OWNER, LIVING_STATE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CIR },
            0,
            new Object[0]));
        mn.instructions.insert(prefix);
    }

    static void patchMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, HIDE_BODY_NAME, HIDE_BODY_DESC);
        if (mn == null) throw new IllegalStateException("Missing " + HIDE_BODY_NAME);
        prependShadowGuard(mn);
        MethodNode enf = findMethod(cn, ENFORCE_HIDE_NAME, HIDE_BODY_DESC);
        if (enf != null) {
            prependShadowGuard(enf);
        }
    }

    static void patchLayer(ClassNode cn) {
        MethodNode orig = findMethod(cn, SUBMIT_NAME, SUBMIT_DESC);
        if (orig == null) throw new IllegalStateException("Missing " + SUBMIT_NAME);
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        orig.name = SUBMIT_IMPL_NAME;

        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC, SUBMIT_NAME, SUBMIT_DESC, null, null);
        InsnList il = wrapper.instructions;
        LabelNode lCall = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRIS_PBR, "isShadowPass", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lCall);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            7,
            new Object[] {
                LAYER_OWNER, POSE_STACK, SUBMIT_COLLECTOR, Opcodes.INTEGER,
                AVATAR_STATE, Opcodes.FLOAT, Opcodes.FLOAT
            },
            0,
            new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new VarInsnNode(Opcodes.FLOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LAYER_OWNER, SUBMIT_IMPL_NAME, SUBMIT_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        wrapper.maxStack = 7;
        wrapper.maxLocals = 7;

        int idx = cn.methods.indexOf(orig);
        cn.methods.add(idx, wrapper);
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode outCn = readCn(out);
        if (outCn.version > Opcodes.V25) {
            throw new IllegalStateException(outCn.name + " classfile version > 69: " + outCn.version);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : outCn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + outCn.name + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : outCn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + outCn.name + ": " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(outCn.name, mn);
        }
        return out;
    }
}
"""


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchFbxSkinsShadowSkip.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    javac, _ = find_java_tools()
    res = subprocess.run([javac, "--release", "25", "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    _, java = find_java_tools()
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    res = subprocess.run([java, "-cp", cp, "PatchFbxSkinsShadowSkip", *args], capture_output=True, text=True)
    return res.returncode, (res.stdout + "\n" + res.stderr).strip()


def rewrite_jar_stripping_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = (
                        zipfile.ZIP_STORED
                        if info.is_dir() or info.filename.lower().endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                        else zipfile.ZIP_DEFLATED
                    )
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in (MIXIN_ENTRY, LAYER_ENTRY):
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
        m_in = wd / "mixin_check.class"
        l_in = wd / "layer_check.class"
        m_in.write_bytes(zf.read(MIXIN_ENTRY))
        l_in.write_bytes(zf.read(LAYER_ENTRY))
    return run_helper(wd, asm_cp, "check", str(m_in), str(l_in))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in (MIXIN_ENTRY, LAYER_ENTRY):
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
        has_sigs = any(is_signature_entry(n) for n in names)
        m_in = wd / "mixin_in.class"
        l_in = wd / "layer_in.class"
        m_out = wd / "mixin_out.class"
        l_out = wd / "layer_out.class"
        for p in (m_out, l_out):
            if p.exists():
                p.unlink()
        m_in.write_bytes(zf.read(MIXIN_ENTRY))
        l_in.write_bytes(zf.read(LAYER_ENTRY))

    rc, msg = run_helper(wd, asm_cp, "apply", str(m_in), str(l_in), str(m_out), str(l_out))
    if rc != 0:
        return rc, msg
    if not m_out.exists() or not l_out.exists():
        return 0, msg

    repls = {MIXIN_ENTRY: m_out.read_bytes(), LAYER_ENTRY: l_out.read_bytes()}
    if has_sigs:
        rewrite_jar_stripping_sigs(jar_path, repls)
    else:
        rewrite_jar_atomic(jar_path, repls)
    verify_zip_integrity(jar_path)
    return 0, msg


def run_self_test(jar_path: Path, wd: Path, asm_cp: str) -> int:
    work_a = wd / "st_a.jar"
    work_b = wd / "st_b.jar"
    shutil.copy2(jar_path, work_a)
    shutil.copy2(jar_path, work_b)

    rc_pre, msg_pre = check_jar(work_a, wd, asm_cp)
    if rc_pre != 1:
        raise AssertionError(f"Expected baseline --check rc=1, got rc={rc_pre}: {msg_pre}")
    rc_a1, msg_a1 = apply_jar(work_a, wd, asm_cp)
    if rc_a1 != 0:
        raise AssertionError(f"Expected first --apply rc=0, got rc={rc_a1}: {msg_a1}")
    sha1 = sha256_file(work_a)
    rc_post, msg_post = check_jar(work_a, wd, asm_cp)
    if rc_post != 0:
        raise AssertionError(f"Expected patched --check rc=0, got rc={rc_post}: {msg_post}")
    rc_a2, msg_a2 = apply_jar(work_a, wd, asm_cp)
    if rc_a2 != 0:
        raise AssertionError(f"Expected second --apply rc=0, got rc={rc_a2}: {msg_a2}")
    sha2 = sha256_file(work_a)
    if sha1 != sha2:
        raise AssertionError(f"Non-idempotent apply: {sha1} != {sha2}")

    rc_b, msg_b = apply_jar(work_b, wd, asm_cp)
    if rc_b != 0:
        raise AssertionError(f"Expected fresh --apply rc=0, got rc={rc_b}: {msg_b}")
    sha_b = sha256_file(work_b)
    if sha1 != sha_b:
        raise AssertionError(f"Non-deterministic apply: {sha1} != {sha_b}")

    with zipfile.ZipFile(work_a, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise AssertionError(f"Corrupt zip entry: {bad}")
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise AssertionError("Duplicate ZIP entries")
        bad_jij = [i.filename for i in zf.infolist() if i.filename.lower().endswith(".jar") and i.compress_type != zipfile.ZIP_STORED]
        if bad_jij:
            raise AssertionError(f"Deflated nested JARs: {bad_jij}")
        sigs = [n for n in names if is_signature_entry(n)]
        if sigs:
            raise AssertionError(f"Leftover signatures: {sigs}")

    print(f"SELF_TEST PASS IDEM=True DET=True sha256={sha1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="fbxskins_shadow_skip_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.self_test:
            return run_self_test(jar_path, wd, asm_cp)
        if args.check:
            rc, msg = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {msg}")
            return rc
        rc, msg = apply_jar(jar_path, wd, asm_cp)
        if rc != 0:
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        print(f"APPLY {jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
