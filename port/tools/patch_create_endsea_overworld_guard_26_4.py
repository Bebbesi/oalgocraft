#!/usr/bin/env python3
"""Guard NativeEndSeaLayers.prepare outside the End to avoid per-frame Vulkan stalls.

Root cause (Create-Suite-26.4.jar / dev.simulated_team.simulated.client.render.NativeEndSeaLayers):
  `EndSeaShadowRenderer.renderShadowMap(LevelRenderState)` returns early whenever
  `EndSeaPhysicsData.of(level) == null` (Overworld, Nether, and any non-End dimension).
  `NativeEndSeaLayers.prepare(LevelRenderState)` does NOT: it writes camera uniforms to
  `EndSeaLayerParams` and invokes `CommandEncoder.submit()`, which on the Vulkan backend
  calls `VulkanCommandEncoder.awaitSubmitCompletion()` -> `vkWaitSemaphores()`, causing a
  synchronous CPU<->GPU pipeline stall every single frame outside the End.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  1. Rename original `public static void prepare(LevelRenderState)` untouched to
     `private static synthetic void oalgo$prepareImpl(LevelRenderState)` so its existing
     stack map frames remain unmodified.
  2. Emit a thin `public static void prepare(LevelRenderState)` wrapper that returns
     immediately unless `registered && state != null && state.cameraRenderState != null
     && Minecraft.getInstance().level != null
     && EndSeaPhysicsData.of(level) != null`, otherwise delegating to `oalgo$prepareImpl`.

  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit `FrameNode`s
  (`F_NEW`) in the wrapper. Every emitted class is checked with `CheckClassAdapter` and
  `Analyzer<>(new BasicVerifier())` on every method. Rewriting uses
  `jar_tools.rewrite_jar_atomic`, preserving entry order, timestamps, attributes, and
  `ZIP_STORED` on nested jars.

Usage:
  python port/tools/patch_create_endsea_overworld_guard_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_endsea_overworld_guard_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "dev/simulated_team/simulated/client/render/NativeEndSeaLayers"
TARGET_ENTRY = TARGET_CLASS + ".class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCreateEndSeaGuard {
    static final String OWNER = "dev/simulated_team/simulated/client/render/NativeEndSeaLayers";
    static final String LEVEL_RENDER_STATE = "net/minecraft/client/renderer/state/level/LevelRenderState";
    static final String LEVEL_RENDER_STATE_DESC = "L" + LEVEL_RENDER_STATE + ";";
    static final String CAMERA_RENDER_STATE_DESC = "Lnet/minecraft/client/renderer/state/level/CameraRenderState;";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String MINECRAFT_DESC = "L" + MINECRAFT + ";";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String CLIENT_LEVEL_DESC = "L" + CLIENT_LEVEL + ";";
    static final String LEVEL_DESC = "Lnet/minecraft/world/level/Level;";
    static final String END_SEA_DATA = "dev/simulated_team/simulated/content/end_sea/EndSeaPhysicsData";
    static final String END_SEA_PHYSICS_DESC = "Ldev/simulated_team/simulated/content/end_sea/EndSeaPhysics;";

    static final String METHOD_NAME = "prepare";
    static final String IMPL_NAME = "oalgo$prepareImpl";
    static final String METHOD_DESC = "(" + LEVEL_RENDER_STATE_DESC + ")V";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("check".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[1]));
            ClassNode cn = readCn(data);
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + OWNER);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + OWNER);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE " + state);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] data = Files.readAllBytes(inPath);
            ClassNode cn = readCn(data);
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + OWNER);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + state);
            }
            patch(cn);
            byte[] out = writeAndVerify(cn);
            String after = inspect(readCn(out));
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + after);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED " + OWNER);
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

    static boolean hasField(ClassNode cn, String name, String desc) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static String inspect(ClassNode cn) {
        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS " + cn.name);
        }
        if (!hasField(cn, "registered", "Z")) {
            throw new IllegalStateException("MISSING_FIELD registered:Z");
        }
        MethodNode prep = findMethod(cn, METHOD_NAME, METHOD_DESC);
        MethodNode impl = findMethod(cn, IMPL_NAME, METHOD_DESC);
        if (prep == null) {
            return "MISSING_PREPARE";
        }
        if (impl == null) {
            boolean hasSubmit = hasMethodCall(
                prep, Opcodes.INVOKEINTERFACE,
                "com/mojang/renderpearl/api/commands/CommandEncoder", "submit", "()V");
            if (!hasSubmit) {
                return "UNEXPECTED_UNPATCHED_PREPARE";
            }
            return "UNPATCHED";
        }
        int expectedImplAccess = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        boolean implAccessOk = (impl.access & expectedImplAccess) == expectedImplAccess
            && (impl.access & Opcodes.ACC_PUBLIC) == 0;
        boolean wrapperCallsOf = hasMethodCall(
            prep, Opcodes.INVOKESTATIC, END_SEA_DATA, "of", "(" + LEVEL_DESC + ")" + END_SEA_PHYSICS_DESC);
        boolean wrapperCallsImpl = hasMethodCall(
            prep, Opcodes.INVOKESTATIC, OWNER, IMPL_NAME, METHOD_DESC);
        boolean wrapperDirectSubmit = hasMethodCall(
            prep, Opcodes.INVOKEINTERFACE,
            "com/mojang/renderpearl/api/commands/CommandEncoder", "submit", "()V");
        if (implAccessOk && wrapperCallsOf && wrapperCallsImpl && !wrapperDirectSubmit) {
            return "PATCHED";
        }
        return "MIXED(implAccessOk=" + implAccessOk + ",callsOf=" + wrapperCallsOf
            + ",callsImpl=" + wrapperCallsImpl + ",directSubmit=" + wrapperDirectSubmit + ")";
    }

    static void patch(ClassNode cn) {
        MethodNode orig = findMethod(cn, METHOD_NAME, METHOD_DESC);
        if (orig == null) {
            throw new IllegalStateException("Original prepare not found");
        }
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.name = IMPL_NAME;

        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, METHOD_NAME, METHOD_DESC, null, null);
        InsnList il = wrapper.instructions;
        LabelNode lRegistered = new LabelNode();
        LabelNode lHasLevel = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "registered", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRegistered));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lRegistered);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { LEVEL_RENDER_STATE }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_RENDER_STATE, "cameraRenderState", CAMERA_RENDER_STATE_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()" + MINECRAFT_DESC, false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", CLIENT_LEVEL_DESC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lHasLevel);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { LEVEL_RENDER_STATE }, 1, new Object[] { CLIENT_LEVEL }));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, END_SEA_DATA, "of", "(" + LEVEL_DESC + ")" + END_SEA_PHYSICS_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, IMPL_NAME, METHOD_DESC, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { LEVEL_RENDER_STATE }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        wrapper.maxStack = 2;
        wrapper.maxLocals = 1;

        int idx = cn.methods.indexOf(orig);
        cn.methods.add(idx, wrapper);
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        // BasicVerifier (data-flow, stack/local types, merges) on every emitted method
        // — mirrors CheckClassAdapter's full class check without needing MC jars on classpath.
        ClassNode outCn = readCn(out);
        for (MethodNode mn : outCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(outCn.name, mn);
        }
        return out;
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchCreateEndSeaGuard.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    javac, _ = find_java_tools()
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    _, java = find_java_tools()
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    res = subprocess.run([java, "-cp", cp, "PatchCreateEndSeaGuard", *args], capture_output=True, text=True)
    out = (res.stdout + "\n" + res.stderr).strip()
    return res.returncode, out


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        cls_file = wd / "check.class"
        cls_file.write_bytes(zf.read(TARGET_ENTRY))
    return run_helper(wd, asm_cp, "check", str(cls_file))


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
                        if info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                        else zipfile.ZIP_DEFLATED
                    )
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        import os
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if TARGET_ENTRY not in names:
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        has_sigs = any(is_signature_entry(entry) for entry in names)
        in_cls = wd / "in.class"
        out_cls = wd / "out.class"
        if out_cls.exists():
            out_cls.unlink()
        in_cls.write_bytes(zf.read(TARGET_ENTRY))
    rc, msg = run_helper(wd, asm_cp, "apply", str(in_cls), str(out_cls))
    if rc != 0:
        return rc, msg
    if not out_cls.exists():
        return 0, msg
    if has_sigs:
        rewrite_jar_stripping_sigs(jar_path, {TARGET_ENTRY: out_cls.read_bytes()})
    else:
        rewrite_jar_atomic(jar_path, {TARGET_ENTRY: out_cls.read_bytes()})
    verify_zip_integrity(jar_path)
    return 0, msg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_endsea_guard_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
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
