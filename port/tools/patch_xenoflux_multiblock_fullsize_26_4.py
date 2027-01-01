#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TechPower-Suite-26.4.jar.

Fixes XenoFlux multiblock visual presentation so formed multiblocks display their
full-size animated 3D machine models cleanly instead of tiny miniatures trapped
inside solid casing cubes:
  1. `AlloyFoundryBER.submit`: removes `CAVITY_FLOOR_LIFT` (`1.005f -> 0.0f`) and
     restores `CORE_MODEL_SCALE` (`0.34f -> 1.0f`).
  2. `MaterialScienceLabBER` (`submit`, `handleClientSteamParticles`): removes
     `CAVITY_FLOOR_LIFT` (`1.005f -> 0.0f`) and restores `CORE_MODEL_SCALE`
     (`0.34f -> 1.0f`).
  3. `QuantumCrucibleBER` (`submit`, `syncPlasmaArcHooks`): removes
     `CAVITY_FLOOR_LIFT` (`1.005f -> 0.0f`) and restores `CORE_MODEL_SCALE`
     (`0.31f -> 1.0f`) without touching `computeQuantumFlickerSurge`.
  4. `CtmCasingBlock`: adds `getRenderShape(BlockState)` returning
     `RenderShape.INVISIBLE` when `CtmCasingBlock.isFormed(state)` is true,
     preserving collision, selection outline, pipes/cables, and Jade/WAILA.
  5. `AbstractMultiblockControllerBlock`: updates `getRenderShape(BlockState)` to
     return `RenderShape.INVISIBLE` when `FORMED` is true, preserving BER rendering,
     GUI interaction, collision, cables, and Jade/WAILA.
  - Adds marker field `private static final boolean oalgo$xenoFullMultiblock26` on
    all 5 classes.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Explicit `FrameNode(F_SAME, 0, null, 0, null)` at every branch target.
  - Verifies with `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`,
    and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` /
    `META-INF/jars/*.jar`, strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP
    integrity, and replaces atomically.

Usage:
  python port/tools/patch_xenoflux_multiblock_fullsize_26_4.py --check <jar> [--asm-dir <dir>]
  python port/tools/patch_xenoflux_multiblock_fullsize_26_4.py --apply <jar> [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGETS = [
    ("foundry", "com/triptech/xenoflux/client/render/AlloyFoundryBER.class"),
    ("lab", "com/triptech/xenoflux/client/render/MaterialScienceLabBER.class"),
    ("quantum", "com/triptech/xenoflux/client/render/QuantumCrucibleBER.class"),
    ("casing", "com/triptech/xenoflux/multiblock/CtmCasingBlock.class"),
    ("controller", "com/triptech/xenoflux/multiblock/AbstractMultiblockControllerBlock.class"),
]
MARKER_FIELD = "oalgo$xenoFullMultiblock26"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchXenoMultiblockFullsize implements Opcodes {
    private static final String MARKER = "oalgo$xenoFullMultiblock26";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String PROPERTY = "net/minecraft/world/level/block/state/properties/Property";
    private static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    private static final String RENDER_SHAPE = "net/minecraft/world/level/block/RenderShape";
    private static final String GET_RENDER_SHAPE_DESC = "(L" + BLOCK_STATE + ";)L" + RENDER_SHAPE + ";";
    private static final String CTM_CASING = "com/triptech/xenoflux/multiblock/CtmCasingBlock";
    private static final String ABS_CTRL = "com/triptech/xenoflux/multiblock/AbstractMultiblockControllerBlock";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean floatEq(Object cst, float target) {
        return (cst instanceof Float f) && Math.abs(f - target) < 1.0e-5f;
    }

    private static int[] patchFloatConstants(MethodNode mn, float scaleTarget) {
        int lifts = 0;
        int scales = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if (floatEq(ldc.cst, 1.005f)) {
                    AbstractInsnNode rep = new InsnNode(FCONST_0);
                    mn.instructions.set(ldc, rep);
                    n = rep;
                    lifts++;
                } else if (floatEq(ldc.cst, scaleTarget)) {
                    AbstractInsnNode rep = new InsnNode(FCONST_1);
                    mn.instructions.set(ldc, rep);
                    n = rep;
                    scales++;
                }
            }
        }
        return new int[] { lifts, scales };
    }

    private static MethodNode buildCasingGetRenderShape() {
        MethodNode mn = new MethodNode(ACC_PROTECTED, "getRenderShape", GET_RENDER_SHAPE_DESC, null, null);
        LabelNode lModel = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, CTM_CASING, "isFormed", "(L" + BLOCK_STATE + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lModel));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, RENDER_SHAPE, "INVISIBLE", "L" + RENDER_SHAPE + ";"));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.instructions.add(lModel);
        mn.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, RENDER_SHAPE, "MODEL", "L" + RENDER_SHAPE + ";"));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildControllerGetRenderShape() {
        MethodNode mn = new MethodNode(ACC_PROTECTED, "getRenderShape", GET_RENDER_SHAPE_DESC, null, null);
        LabelNode lModel = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(IFNULL, lModel));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, ABS_CTRL, "FORMED", "L" + BOOL_PROP + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "hasProperty", "(L" + PROPERTY + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lModel));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, ABS_CTRL, "FORMED", "L" + BOOL_PROP + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lModel));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, RENDER_SHAPE, "INVISIBLE", "L" + RENDER_SHAPE + ";"));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.instructions.add(lModel);
        mn.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, RENDER_SHAPE, "MODEL", "L" + RENDER_SHAPE + ";"));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    private static void verifyBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + " " + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (hasField(cn, MARKER)) {
            System.out.println("STATUS=OK");
            return;
        }
        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        if ("foundry".equals(kind)) {
            int lifts = 0, scales = 0;
            for (MethodNode mn : cn.methods) {
                if ("submit".equals(mn.name) && mn.desc.contains("FoundryRenderState")) {
                    int[] r = patchFloatConstants(mn, 0.34f);
                    lifts += r[0];
                    scales += r[1];
                }
            }
            if (lifts != 1 || scales != 3) {
                throw new IllegalStateException("AlloyFoundryBER expected 1 lift + 3 scales, got " + lifts + " + " + scales);
            }
        } else if ("lab".equals(kind)) {
            int lifts = 0, scales = 0;
            for (MethodNode mn : cn.methods) {
                if (("submit".equals(mn.name) && mn.desc.contains("LabRenderState"))
                        || "handleClientSteamParticles".equals(mn.name)) {
                    int[] r = patchFloatConstants(mn, 0.34f);
                    lifts += r[0];
                    scales += r[1];
                }
            }
            if (lifts != 2 || scales != 4) {
                throw new IllegalStateException("MaterialScienceLabBER expected 2 lifts + 4 scales, got " + lifts + " + " + scales);
            }
        } else if ("quantum".equals(kind)) {
            int lifts = 0, scales = 0;
            for (MethodNode mn : cn.methods) {
                if (("submit".equals(mn.name) && mn.desc.contains("QuantumCrucibleRenderState"))
                        || "syncPlasmaArcHooks".equals(mn.name)) {
                    int[] r = patchFloatConstants(mn, 0.31f);
                    lifts += r[0];
                    scales += r[1];
                }
            }
            if (lifts != 2 || scales != 4) {
                throw new IllegalStateException("QuantumCrucibleBER expected 2 lifts + 4 scales, got " + lifts + " + " + scales);
            }
        } else if ("casing".equals(kind)) {
            cn.methods.removeIf(m -> "getRenderShape".equals(m.name) && GET_RENDER_SHAPE_DESC.equals(m.desc));
            cn.methods.add(buildCasingGetRenderShape());
        } else if ("controller".equals(kind)) {
            boolean found = cn.methods.removeIf(m -> "getRenderShape".equals(m.name) && GET_RENDER_SHAPE_DESC.equals(m.desc));
            if (!found) {
                throw new IllegalStateException("AbstractMultiblockControllerBlock missing getRenderShape");
            }
            cn.methods.add(buildControllerGetRenderShape());
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_all(mode: str, jar_path: Path, asm_cp: str) -> tuple[bool, dict[str, bytes]]:
    javac, java = find_java_tools()
    replacements: dict[str, bytes] = {}
    all_ok = True
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        src = tmp / "PatchXenoMultiblockFullsize.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for kind, entry in TARGETS:
                if entry not in names:
                    raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                in_cls = tmp / f"{kind}_in.class"
                out_cls = tmp / f"{kind}_out.class"
                in_cls.write_bytes(zf.read(entry))
                run = subprocess.run(
                    [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchXenoMultiblockFullsize", kind, mode, str(in_cls), str(out_cls)],
                    capture_output=True,
                    text=True,
                )
                if run.returncode != 0:
                    raise RuntimeError(f"java failed for {kind}:\n{run.stdout}\n{run.stderr}")
                status = ""
                for line in run.stdout.splitlines():
                    if line.startswith("STATUS="):
                        status = line.split("=", 1)[1].strip()
                if status == "PENDING":
                    all_ok = False
                elif status == "PATCHED":
                    all_ok = False
                    replacements[entry] = out_cls.read_bytes()
                elif status != "OK":
                    raise RuntimeError(f"Unexpected status '{status}' for {kind}")
    return all_ok, replacements


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR", help="Check whether patch is applied (0=OK, 1=PENDING)")
    group.add_argument("--apply", metavar="JAR", help="Apply patch idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    args = parser.parse_args()

    jar_path = Path(args.check or args.apply)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        mode = "--check" if args.check else "--apply"
        all_ok, replacements = run_all(mode, jar_path, asm_cp)
        if args.check:
            print("CHECK=OK" if all_ok else "CHECK=PENDING")
            return 0 if all_ok else 1
        if replacements:
            rewrite_jar(jar_path, replacements)
            print(f"APPLIED {len(replacements)} classes to {jar_path.name}")
        else:
            print(f"ALREADY_APPLIED {jar_path.name}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
