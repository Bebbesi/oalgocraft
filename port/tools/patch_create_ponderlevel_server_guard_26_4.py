#!/usr/bin/env python3
"""Guard Create's server-side `instanceof PonderLevel` checks against dedicated-server crash.

Root cause (Create-Suite-26.4.jar):
  In MC 26.4, `net.createmod.ponder.api.client.level.PonderLevel` directly implements
  `net.minecraft.client.renderer.block.BlockAndTintGetter`, which is a client-only class.
  On a dedicated server, executing `level instanceof PonderLevel` forces classloading of
  `PonderLevel` and crashes immediately with:
    `java.lang.NoClassDefFoundError: net/minecraft/client/renderer/block/BlockAndTintGetter`

  Two common/server classes in `Create-Suite-26.4.jar` execute `instanceof PonderLevel`
  without checking `FMLEnvironment.getDist().isClient()` first:
  1. `com/simibubi/create/content/logistics/box/PackageEntity.tick()V` — crashes the
     dedicated server every tick whenever any `create:package` entity is loaded.
  2. `com/simibubi/create/content/fluids/FlowSource$FluidHandler.manageSource(Level, BlockEntity)V`
     — crashes if `manageSource` is called on any non-`ServerLevel` on a dedicated server
     (for example a server-side `SchematicLevel`).

Fix (idempotent, deterministic, OW2 ASM 9.x):
  For each target class/method:
  1. Replace `INSTANCEOF net/createmod/ponder/api/client/level/PonderLevel` with
     `INVOKESTATIC <OWNER>.oalgo$isPonderLevel(Lnet/minecraft/world/level/Level;)Z`.
     Because both instructions pop a `Level` reference and push an `int` (`0`/`1`), the
     existing method's control flow, stack map frames, and line numbers stay untouched.
  2. Emit a `private static synthetic boolean oalgo$isPonderLevel(Level level)` helper:
       if (level == null || !FMLEnvironment.getDist().isClient()) return false;
       return level instanceof PonderLevel;
     On a dedicated server, `FMLEnvironment.getDist().isClient()` returns `false`, so
     `instanceof PonderLevel` is never executed and `PonderLevel` / `BlockAndTintGetter`
     are never resolved. On a client (including Ponder scenes), behavior is identical to
     upstream Create.

  Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit `FrameNode`s
  (`F_NEW`) in the synthetic helper. Every emitted class is checked with `CheckClassAdapter`
  and `Analyzer<>(new BasicVerifier())` on every method. Rewriting uses
  `jar_tools.rewrite_jar_atomic`, preserving entry order, timestamps, attributes, and
  `ZIP_STORED` on nested jars.

Usage:
  python port/tools/patch_create_ponderlevel_server_guard_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_ponderlevel_server_guard_26_4.py --apply <jar_or_mods_dir>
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

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGETS: tuple[tuple[str, str, str], ...] = (
    (
        "com/simibubi/create/content/logistics/box/PackageEntity",
        "tick",
        "()V",
    ),
    (
        "com/simibubi/create/content/fluids/FlowSource$FluidHandler",
        "manageSource",
        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/entity/BlockEntity;)V",
    ),
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCreatePonderLevelServerGuard {
    static final String PONDER_LEVEL = "net/createmod/ponder/api/client/level/PonderLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String LEVEL_DESC = "L" + LEVEL + ";";
    static final String FML_ENV = "net/neoforged/fml/loading/FMLEnvironment";
    static final String DIST = "net/neoforged/api/distmarker/Dist";
    static final String DIST_DESC = "L" + DIST + ";";
    static final String HELPER_NAME = "oalgo$isPonderLevel";
    static final String HELPER_DESC = "(" + LEVEL_DESC + ")Z";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String owner = args[1];
        String methodName = args[2];
        String methodDesc = args[3];
        if ("check".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[4]));
            ClassNode cn = readCn(data);
            String state = inspect(cn, owner, methodName, methodDesc);
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + owner);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + owner);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE " + owner + " " + state);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[4]);
            Path outPath = Path.of(args[5]);
            byte[] data = Files.readAllBytes(inPath);
            ClassNode cn = readCn(data);
            String state = inspect(cn, owner, methodName, methodDesc);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + owner);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + owner + " " + state);
            }
            patch(cn, owner, methodName, methodDesc);
            byte[] out = writeAndVerify(cn);
            String after = inspect(readCn(out), owner, methodName, methodDesc);
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + owner + " " + after);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED " + owner);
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

    static int countPonderInstanceof(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && PONDER_LEVEL.equals(ti.desc)) {
                count++;
            }
        }
        return count;
    }

    static int countHelperCalls(MethodNode mn, String owner) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && owner.equals(mi.owner)
                    && HELPER_NAME.equals(mi.name)
                    && HELPER_DESC.equals(mi.desc)) {
                count++;
            }
        }
        return count;
    }

    static boolean helperLooksValid(MethodNode helper) {
        int expectedAccess = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        if ((helper.access & expectedAccess) != expectedAccess) return false;
        boolean callsGetDist = false;
        boolean callsIsClient = false;
        boolean checksInstanceof = false;
        for (AbstractInsnNode n = helper.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && FML_ENV.equals(mi.owner)
                        && "getDist".equals(mi.name)
                        && ("()" + DIST_DESC).equals(mi.desc)) {
                    callsGetDist = true;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && DIST.equals(mi.owner)
                        && "isClient".equals(mi.name)
                        && "()Z".equals(mi.desc)) {
                    callsIsClient = true;
                }
            } else if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && PONDER_LEVEL.equals(ti.desc)) {
                checksInstanceof = true;
            }
        }
        return callsGetDist && callsIsClient && checksInstanceof;
    }

    static String inspect(ClassNode cn, String owner, String methodName, String methodDesc) {
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS " + cn.name + " expected " + owner);
        }
        MethodNode target = findMethod(cn, methodName, methodDesc);
        if (target == null) {
            return "MISSING_METHOD(" + methodName + methodDesc + ")";
        }
        MethodNode helper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        int rawInstanceof = countPonderInstanceof(target);
        int helperCalls = countHelperCalls(target, owner);
        if (helper == null) {
            if (rawInstanceof >= 1 && helperCalls == 0) {
                return "UNPATCHED";
            }
            return "UNEXPECTED_NO_HELPER(raw=" + rawInstanceof + ",calls=" + helperCalls + ")";
        }
        if (rawInstanceof == 0 && helperCalls >= 1 && helperLooksValid(helper)) {
            return "PATCHED";
        }
        return "MIXED(raw=" + rawInstanceof + ",calls=" + helperCalls + ",helperValid=" + helperLooksValid(helper) + ")";
    }

    static void patch(ClassNode cn, String owner, String methodName, String methodDesc) {
        MethodNode target = findMethod(cn, methodName, methodDesc);
        if (target == null) {
            throw new IllegalStateException("Target method not found: " + methodName + methodDesc);
        }
        int replaced = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && PONDER_LEVEL.equals(ti.desc)) {
                MethodInsnNode call = new MethodInsnNode(
                    Opcodes.INVOKESTATIC, owner, HELPER_NAME, HELPER_DESC, false);
                target.instructions.set(ti, call);
                replaced++;
            }
            n = next;
        }
        if (replaced == 0) {
            throw new IllegalStateException("No INSTANCEOF PonderLevel found in " + owner + "." + methodName);
        }

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = helper.instructions;
        LabelNode lFalse = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist", "()" + DIST_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PONDER_LEVEL));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { LEVEL }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        helper.maxStack = 1;
        helper.maxLocals = 1;
        cn.methods.add(helper);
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
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchCreatePonderLevelServerGuard.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    javac, _ = find_java_tools()
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    _, java = find_java_tools()
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    res = subprocess.run([java, "-cp", cp, "PatchCreatePonderLevelServerGuard", *args], capture_output=True, text=True)
    out = (res.stdout + "\n" + res.stderr).strip()
    return res.returncode, out


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    messages: list[str] = []
    any_unpatched = False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for idx, (owner, method_name, method_desc) in enumerate(TARGETS):
            entry = owner + ".class"
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
            cls_file = wd / f"check_{idx}.class"
            cls_file.write_bytes(zf.read(entry))
            rc, msg = run_helper(wd, asm_cp, "check", owner, method_name, method_desc, str(cls_file))
            messages.append(msg)
            if rc == 1:
                any_unpatched = True
            elif rc != 0:
                return 2, "; ".join(messages)
    return (1 if any_unpatched else 0), "; ".join(messages)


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


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    replacements: dict[str, bytes] = {}
    messages: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        has_sigs = any(is_signature_entry(entry) for entry in names)
        for idx, (owner, method_name, method_desc) in enumerate(TARGETS):
            entry = owner + ".class"
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
            in_cls = wd / f"in_{idx}.class"
            out_cls = wd / f"out_{idx}.class"
            if out_cls.exists():
                out_cls.unlink()
            in_cls.write_bytes(zf.read(entry))
            rc, msg = run_helper(wd, asm_cp, "apply", owner, method_name, method_desc, str(in_cls), str(out_cls))
            messages.append(msg)
            if rc != 0:
                return rc, "; ".join(messages)
            if out_cls.exists():
                replacements[entry] = out_cls.read_bytes()
    if not replacements:
        return 0, "; ".join(messages)
    if has_sigs:
        rewrite_jar_stripping_sigs(jar_path, replacements)
    else:
        rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    return 0, "; ".join(messages)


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
    with tempfile.TemporaryDirectory(prefix="create_ponderlevel_guard_") as td:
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
