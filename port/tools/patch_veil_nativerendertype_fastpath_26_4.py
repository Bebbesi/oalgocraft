#!/usr/bin/env python3
"""Fast-path Veil NativeRenderTypeDraws when no native Veil render type is prepared.

Root cause (sable-neoforge-26.4-2.0.7.jar -> META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar):
  `foundry.veil.impl.client.render.rendertype.NativeRenderTypeDraws` stores `TYPES` and
  `PREPARED` in `Collections.synchronizedMap(new WeakHashMap<>())`. On every Minecraft
  `RenderType.prepare()` and draw call, Veil acquires the monitor lock and hashes
  `PreparedRenderType` (`ImmutableList.hashCode()`) even when zero Veil native render
  types are registered/prepared for the current frame.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Patches `NativeRenderTypeDraws` inside the nested JiJ Veil jar (keeping the outer
  nested jar stored with `ZIP_STORED` via `jar_tools.rewrite_jar_atomic`):
    - Adds `private static volatile boolean oalgo$hasPrepared`.
    - Wraps `capture`, `layered`, `draw`, `captureMesh`, `flush`, `drawPending`,
      and `unbindRuntime` (renaming each original untouched to `private static synthetic
      oalgo$<name>Impl` so existing stack map frames remain intact).
    - `capture` returns immediately when `TYPES.isEmpty()` or `TYPES.get(type) == null`;
      otherwise sets `oalgo$hasPrepared = true` and delegates.
    - `layered` and `draw` return immediately (`void` / `false`) when `!oalgo$hasPrepared`.
    - `captureMesh` sets `oalgo$hasPrepared = true` before delegating.
    - `flush`, `unbindRuntime`, and `drawPending` (when `stage == Stage.END_MAIN`) clear
      `oalgo$hasPrepared = false`.

  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit `FrameNode`s
  (`F_NEW`) and verifies every emitted method with `CheckClassAdapter(cw, true)` and
  `Analyzer<>(new BasicVerifier())`.

Usage:
  python port/tools/patch_veil_nativerendertype_fastpath_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_veil_nativerendertype_fastpath_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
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

TARGET_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
NESTED_VEIL_ENTRY = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar"
TARGET_CLASS = "foundry/veil/impl/client/render/rendertype/NativeRenderTypeDraws"
TARGET_ENTRY = TARGET_CLASS + ".class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchVeilNativeRenderTypeFastpath {
    static final String OWNER = "foundry/veil/impl/client/render/rendertype/NativeRenderTypeDraws";
    static final String FLAG_FIELD = "oalgo$hasPrepared";
    static final String MAP = "java/util/Map";
    static final String RENDER_TYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    static final String PREPARED_RT = "net/minecraft/client/renderer/rendertype/PreparedRenderType";
    static final String LIST = "java/util/List";
    static final String EXEC_INFO = "net/minecraft/client/renderer/StagedVertexBuffer$ExecuteInfo";
    static final String RENDER_PASS = "com/mojang/renderpearl/api/commands/RenderPass";
    static final String VERTEX_ARRAY = "foundry/veil/api/client/render/vertex/VertexArray";
    static final String MATRIX4FC = "org/joml/Matrix4fc";
    static final String CONSUMER = "java/util/function/Consumer";
    static final String CMD_ENCODER = "com/mojang/renderpearl/api/commands/CommandEncoder";
    static final String SUBMISSION = "foundry/veil/impl/client/render/rendertype/NativeRenderTypeDraws$Submission";
    static final String STAGE = "foundry/veil/api/event/VeilRenderLevelStageEvent$Stage";
    static final String CONTEXT = "foundry/veil/api/event/VeilRenderLevelStageEvent$Context";

    record TargetSpec(String name, String impl, String desc) {}

    static final TargetSpec CAPTURE = new TargetSpec(
        "capture", "oalgo$captureImpl",
        "(L" + RENDER_TYPE + ";L" + PREPARED_RT + ";)V");
    static final TargetSpec LAYERED = new TargetSpec(
        "layered", "oalgo$layeredImpl",
        "(L" + PREPARED_RT + ";L" + LIST + ";)V");
    static final TargetSpec DRAW = new TargetSpec(
        "draw", "oalgo$drawImpl",
        "(L" + PREPARED_RT + ";L" + EXEC_INFO + ";L" + RENDER_PASS + ";)Z");
    static final TargetSpec CAPTURE_MESH = new TargetSpec(
        "captureMesh", "oalgo$captureMeshImpl",
        "(L" + RENDER_TYPE + ";L" + VERTEX_ARRAY + ";L" + MATRIX4FC + ";L" + CONSUMER + ";)V");
    static final TargetSpec FLUSH = new TargetSpec(
        "flush", "oalgo$flushImpl",
        "(L" + CMD_ENCODER + ";)L" + SUBMISSION + ";");
    static final TargetSpec DRAW_PENDING = new TargetSpec(
        "drawPending", "oalgo$drawPendingImpl",
        "(L" + STAGE + ";L" + CONTEXT + ";)V");
    static final TargetSpec UNBIND_RUNTIME = new TargetSpec(
        "unbindRuntime", "oalgo$unbindRuntimeImpl",
        "()V");

    static final TargetSpec[] ALL = {
        CAPTURE, LAYERED, DRAW, CAPTURE_MESH, FLUSH, DRAW_PENDING, UNBIND_RUNTIME
    };

    static final int IMPL_ACCESS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    static final int VIS_MASK = Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("check".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(args[1])));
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
            ClassNode cn = readCn(Files.readAllBytes(inPath));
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

    static boolean callsImpl(MethodNode mn, String implName, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && OWNER.equals(mi.owner)
                    && implName.equals(mi.name)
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
        if (!hasField(cn, "TYPES", "Ljava/util/Map;") || !hasField(cn, "PREPARED", "Ljava/util/Map;")) {
            throw new IllegalStateException("MISSING_EXPECTED_FIELDS");
        }
        boolean flagPresent = hasField(cn, FLAG_FIELD, "Z");
        int implCount = 0;
        int wrapperOk = 0;
        for (TargetSpec s : ALL) {
            MethodNode orig = findMethod(cn, s.name(), s.desc());
            if (orig == null) {
                return "MISSING_METHOD " + s.name() + s.desc();
            }
            MethodNode impl = findMethod(cn, s.impl(), s.desc());
            if (impl != null) {
                implCount++;
                if ((impl.access & IMPL_ACCESS) == IMPL_ACCESS && callsImpl(orig, s.impl(), s.desc())) {
                    wrapperOk++;
                }
            }
        }
        if (!flagPresent && implCount == 0) {
            return "UNPATCHED";
        }
        if (flagPresent && implCount == ALL.length && wrapperOk == ALL.length) {
            return "PATCHED";
        }
        return "MIXED(flag=" + flagPresent + ",impls=" + implCount + ",wrapperOk=" + wrapperOk + ")";
    }

    static MethodNode renameToImpl(ClassNode cn, TargetSpec s) {
        MethodNode orig = findMethod(cn, s.name(), s.desc());
        if (orig == null) {
            throw new IllegalStateException("Missing method: " + s.name() + s.desc());
        }
        int wrapperAccess = orig.access & VIS_MASK;
        orig.access = IMPL_ACCESS;
        orig.name = s.impl();
        MethodNode wrapper = new MethodNode(wrapperAccess, s.name(), s.desc(), null, null);
        int idx = cn.methods.indexOf(orig);
        cn.methods.add(idx, wrapper);
        return wrapper;
    }

    static void patch(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            FLAG_FIELD, "Z", null, null));

        // 1. capture(RenderType, PreparedRenderType)V
        {
            MethodNode w = renameToImpl(cn, CAPTURE);
            InsnList il = w.instructions;
            LabelNode lLookup = new LabelNode();
            LabelNode lCall = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "TYPES", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLookup));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lLookup);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { RENDER_TYPE, PREPARED_RT }, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "TYPES", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCall));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lCall);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { RENDER_TYPE, PREPARED_RT }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, CAPTURE.impl(), CAPTURE.desc(), false));
            il.add(new InsnNode(Opcodes.RETURN));
            w.maxStack = 2;
            w.maxLocals = 2;
        }

        // 2. layered(PreparedRenderType, List)V
        {
            MethodNode w = renameToImpl(cn, LAYERED);
            InsnList il = w.instructions;
            LabelNode lCall = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lCall);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { PREPARED_RT, LIST }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, LAYERED.impl(), LAYERED.desc(), false));
            il.add(new InsnNode(Opcodes.RETURN));
            w.maxStack = 2;
            w.maxLocals = 2;
        }

        // 3. draw(PreparedRenderType, ExecuteInfo, RenderPass)Z
        {
            MethodNode w = renameToImpl(cn, DRAW);
            InsnList il = w.instructions;
            LabelNode lCall = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCall);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { PREPARED_RT, EXEC_INFO, RENDER_PASS }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, DRAW.impl(), DRAW.desc(), false));
            il.add(new InsnNode(Opcodes.IRETURN));
            w.maxStack = 3;
            w.maxLocals = 3;
        }

        // 4. captureMesh(RenderType, VertexArray, Matrix4fc, Consumer)V
        {
            MethodNode w = renameToImpl(cn, CAPTURE_MESH);
            InsnList il = w.instructions;
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, CAPTURE_MESH.impl(), CAPTURE_MESH.desc(), false));
            il.add(new InsnNode(Opcodes.RETURN));
            w.maxStack = 4;
            w.maxLocals = 4;
        }

        // 5. flush(CommandEncoder)Submission
        {
            MethodNode w = renameToImpl(cn, FLUSH);
            InsnList il = w.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, FLUSH.impl(), FLUSH.desc(), false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(new InsnNode(Opcodes.ARETURN));
            w.maxStack = 2;
            w.maxLocals = 1;
        }

        // 6. drawPending(Stage, Context)V
        {
            MethodNode w = renameToImpl(cn, DRAW_PENDING);
            InsnList il = w.instructions;
            LabelNode lEnd = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, DRAW_PENDING.impl(), DRAW_PENDING.desc(), false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STAGE, "END_MAIN", "L" + STAGE + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lEnd));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(lEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { STAGE, CONTEXT }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            w.maxStack = 2;
            w.maxLocals = 2;
        }

        // 7. unbindRuntime()V
        {
            MethodNode w = renameToImpl(cn, UNBIND_RUNTIME);
            InsnList il = w.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, UNBIND_RUNTIME.impl(), UNBIND_RUNTIME.desc(), false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FLAG_FIELD, "Z"));
            il.add(new InsnNode(Opcodes.RETURN));
            w.maxStack = 1;
            w.maxLocals = 0;
        }
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode outCn = readCn(out);
        for (MethodNode mn : outCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(outCn.name, mn);
        }
        return out;
    }
}
"""


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchVeilNativeRenderTypeFastpath.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    javac, _ = find_java_tools()
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    _, java = find_java_tools()
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    res = subprocess.run([java, "-cp", cp, "PatchVeilNativeRenderTypeFastpath", *args], capture_output=True, text=True)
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
                        if info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                        else zipfile.ZIP_DEFLATED
                    )
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zouter:
        if NESTED_VEIL_ENTRY not in zouter.namelist():
            return 2, f"MISSING_NESTED_JAR {NESTED_VEIL_ENTRY}"
        nested_path = wd / "veil_check.jar"
        nested_path.write_bytes(zouter.read(NESTED_VEIL_ENTRY))
    with zipfile.ZipFile(nested_path, "r") as zinner:
        if TARGET_ENTRY not in zinner.namelist():
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        cls_path = wd / "check.class"
        cls_path.write_bytes(zinner.read(TARGET_ENTRY))
    return run_helper(wd, asm_cp, "check", str(cls_path))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zouter:
        names = set(zouter.namelist())
        if NESTED_VEIL_ENTRY not in names:
            return 2, f"MISSING_NESTED_JAR {NESTED_VEIL_ENTRY}"
        outer_has_sigs = any(is_signature_entry(n) for n in names)
        nested_info = zouter.getinfo(NESTED_VEIL_ENTRY)
        nested_path = wd / "veil_work.jar"
        nested_path.write_bytes(zouter.read(NESTED_VEIL_ENTRY))

    with zipfile.ZipFile(nested_path, "r") as zinner:
        in_names = set(zinner.namelist())
        if TARGET_ENTRY not in in_names:
            return 2, f"MISSING_CLASS {TARGET_ENTRY}"
        inner_has_sigs = any(is_signature_entry(n) for n in in_names)
        in_cls = wd / "in.class"
        out_cls = wd / "out.class"
        if out_cls.exists():
            out_cls.unlink()
        in_cls.write_bytes(zinner.read(TARGET_ENTRY))

    rc, msg = run_helper(wd, asm_cp, "apply", str(in_cls), str(out_cls))
    if rc != 0:
        return rc, msg
    if not out_cls.exists():
        return 0, msg

    if inner_has_sigs:
        rewrite_jar_stripping_sigs(nested_path, {TARGET_ENTRY: out_cls.read_bytes()})
    else:
        rewrite_jar_atomic(nested_path, {TARGET_ENTRY: out_cls.read_bytes()})
    verify_zip_integrity(nested_path)

    if outer_has_sigs:
        rewrite_jar_stripping_sigs(jar_path, {NESTED_VEIL_ENTRY: nested_path.read_bytes()})
    else:
        rewrite_jar_atomic(jar_path, {NESTED_VEIL_ENTRY: nested_path.read_bytes()})
    verify_zip_integrity(jar_path)

    with zipfile.ZipFile(jar_path, "r") as zchk:
        after_info = zchk.getinfo(NESTED_VEIL_ENTRY)
        if nested_info.compress_type == zipfile.ZIP_STORED and after_info.compress_type != zipfile.ZIP_STORED:
            return 2, f"NESTED_JAR_NOT_STORED compress_type={after_info.compress_type}"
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
    with tempfile.TemporaryDirectory(prefix="veil_nrt_fastpath_") as td:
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
