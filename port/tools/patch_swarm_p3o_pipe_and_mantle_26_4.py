#!/usr/bin/env python3
"""p3o fix for Create FluidPipeBlock hitbox, RecordingVertexConsumer crash, and Mantle tryTransfer NPE (MC 26.4).

Root causes (caught live on dedicated server & Vulkan client, #677/#679):
  1. **`Create-Suite-26.4.jar` — `com/simibubi/create/content/fluids/pipes/FluidPipeBlock.<init>`:**
     MC 26.4 `PipeBlock.<init>(float apothem, Properties)` takes pixels (`0..16`,
     e.g. `ChorusPlantBlock` passes `10.0f`). `FluidPipeBlock.<init>` still passes
     the 1.21.1 block-fraction `0.25f` -> microscopic `0.25px` `[7.875, 8.125]`
     hitbox making `create:fluid_pipe`, `copycats:copycat_fluid_pipe`, and
     `createcasing` `CustomFluidPipeBlock` nearly impossible to aim at, mine, or wrench.
  2. **`Create-Suite-26.4.jar` — `com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer.replay`:**
     When a Create / Railways block entity renderer (e.g. `railways:semaphore`)
     draws a `SuperByteBuffer` into a `RenderType` whose `VertexFormat` expects
     elements omitted by the caller (e.g. `RenderTypes.additive()` ->
     `entityTranslucentEmissive` `NEW_ENTITY` requiring `UV1` overlay), `replay()`
     only emits attributes whose flag bit was set, leaving `BufferBuilder.elementsToFill`
     non-zero and crashing the client render frame with
     `IllegalStateException: Missing elements in vertex:`.
  3. **`Mantle-26.4-1.11-port.5.jar` — `slimeknights/mantle/fluid/FluidTransferHelper.tryTransfer`:**
     `ResourceHandlerUtil.moveFirst(...)` can return `null` when no fluid is moved
     (e.g. right-clicking `SearedTankBlock` with an empty/incompatible bucket).
     `tryTransfer` immediately calls `moved.isEmpty()` without a null check, throwing
     `NullPointerException` on the server packet thread and kicking the player with
     `Network Protocol Error`.

Fixes (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly commutative with PR #162, #163, #164, #165, #166, preserving
`ZIP_STORED` on all `*.jar` entries & all EBS scopes):
  1. `FluidPipeBlock.<init>`: patches `ldc 0.25f` -> `ldc 8.0f` before `PipeBlock.<init>`.
  2. `CreateSubmitNodeBufferSource$RecordingVertexConsumer`: adds
     `private static void oalgo$fillMissingVertexElements(VertexConsumer, int)` and
     invokes it at the end of each vertex in `replay()` to populate any omitted
     vertex attributes with safe vanilla defaults (`white`, `uv(0,0)`, `uv1(0,10)`
     `NO_OVERLAY`, `uv2(240,240)` `FULL_BRIGHT`, `uv3(0,0)`, `normal(0,1,0)`,
     `lineWidth(1.0f)` — guaranteed no-ops in `BufferBuilder.beginElement` whenever
     the active `VertexFormat` does not include that element).
  3. `FluidTransferHelper.tryTransfer`: inserts `aload 4; ifnull <tx-close-label>`
     immediately before `moved.isEmpty()` so `null` cleanly closes the `Transaction`
     and returns `FluidStack.EMPTY`.

Usage:
  python -B port/tools/patch_swarm_p3o_pipe_and_mantle_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3o_pipe_and_mantle_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

PIPE_CLASS = "com/simibubi/create/content/fluids/pipes/FluidPipeBlock.class"
VERTEX_CLASS = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer.class"
MANTLE_FLUID_CLASS = "slimeknights/mantle/fluid/FluidTransferHelper.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchPipeMantleVertex {
    static final String PIPE_SUPER = "net/minecraft/world/level/block/PipeBlock";
    static final String PIPE_CTOR_DESC = "(FLnet/minecraft/world/level/block/state/BlockBehaviour$Properties;)V";
    static final String FLUID_PIPE_CTOR_DESC = "(Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;)V";

    static final String VERTEX_OWNER =
            "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer";
    static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String VERTEX_CONSUMER_DESC = "L" + VERTEX_CONSUMER + ";";
    static final String FILL_HELPER = "oalgo$fillMissingVertexElements";
    static final String FILL_HELPER_DESC = "(" + VERTEX_CONSUMER_DESC + "I)V";

    static final String TRY_TRANSFER_DESC =
            "(Lnet/neoforged/neoforge/transfer/ResourceHandler;"
            + "Lnet/neoforged/neoforge/transfer/ResourceHandler;I)"
            + "Lnet/neoforged/neoforge/fluids/FluidStack;";
    static final String RESOURCE_STACK = "net/neoforged/neoforge/transfer/resource/ResourceStack";
    static final String MOVE_FIRST_OWNER = "net/neoforged/neoforge/transfer/ResourceHandlerUtil";

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + check.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static boolean patchPipe(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode ctor = null;
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name) && FLUID_PIPE_CTOR_DESC.equals(m.desc)) {
                ctor = m;
                break;
            }
        }
        if (ctor == null) {
            throw new IllegalStateException("Missing FluidPipeBlock.<init>(Properties)V");
        }

        LdcInsnNode targetLdc = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && PIPE_SUPER.equals(mi.owner)
                    && "<init>".equals(mi.name)
                    && PIPE_CTOR_DESC.equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi.getPrevious());
                AbstractInsnNode p0 = (p1 != null) ? prevReal(p1.getPrevious()) : null;
                if (p1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                        && p0 instanceof LdcInsnNode ldc && ldc.cst instanceof Float) {
                    targetLdc = ldc;
                    break;
                }
            }
        }
        if (targetLdc == null) {
            throw new IllegalStateException("Missing expected PipeBlock.<init>(float, Properties) in FluidPipeBlock");
        }
        float val = ((Float) targetLdc.cst).floatValue();
        if (Math.abs(val - 8.0f) < 1e-6f) {
            return false;
        }
        if (Math.abs(val - 0.25f) > 1e-6f) {
            throw new IllegalStateException("Unexpected FluidPipeBlock apothem constant: " + val);
        }
        if (!apply) {
            return true;
        }

        targetLdc.cst = Float.valueOf(8.0f);
        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    static boolean patchVertex(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode replay = null;
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if ("replay".equals(m.name) && ("(" + VERTEX_CONSUMER_DESC + ")V").equals(m.desc)) {
                replay = m;
            } else if (FILL_HELPER.equals(m.name) && FILL_HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
            }
        }
        if (replay == null) {
            throw new IllegalStateException("Missing RecordingVertexConsumer.replay(VertexConsumer)V");
        }

        boolean hasCall = false;
        IincInsnNode loopInc = null;
        for (AbstractInsnNode n = replay.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && VERTEX_OWNER.equals(mi.owner)
                    && FILL_HELPER.equals(mi.name)
                    && FILL_HELPER_DESC.equals(mi.desc)) {
                hasCall = true;
            } else if (n instanceof IincInsnNode iinc && iinc.var == 2 && iinc.incr == 1) {
                loopInc = iinc;
            }
        }
        if (loopInc == null) {
            throw new IllegalStateException("Missing loop increment (iinc 2, 1) in RecordingVertexConsumer.replay");
        }
        if (hasHelper && hasCall) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!hasCall) {
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 1));
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new FieldInsnNode(Opcodes.GETFIELD, VERTEX_OWNER, "flags", "[I"));
            call.add(new VarInsnNode(Opcodes.ILOAD, 2));
            call.add(new InsnNode(Opcodes.IALOAD));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VERTEX_OWNER, FILL_HELPER, FILL_HELPER_DESC, false));
            replay.instructions.insertBefore(loopInc, call);
        }

        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    FILL_HELPER,
                    FILL_HELPER_DESC,
                    null,
                    null);
            Object[] locals = new Object[] { VERTEX_CONSUMER, Opcodes.INTEGER };
            Object[] empty = new Object[0];

            LabelNode lAfterColor = new LabelNode();
            LabelNode lAfterUv = new LabelNode();
            LabelNode lAfterUv1 = new LabelNode();
            LabelNode lAfterUv2 = new LabelNode();
            LabelNode lAfterNormal = new LabelNode();
            LabelNode lAfterLineWidth = new LabelNode();

            // if ((flags & 1) == 0) target.setColor(255, 255, 255, 255);
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
            helper.instructions.add(new InsnNode(Opcodes.IAND));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterColor));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setColor",
                    "(IIII)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(lAfterColor);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, empty));

            // if ((flags & 2) == 0) target.setUv(0.0f, 0.0f);
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_2));
            helper.instructions.add(new InsnNode(Opcodes.IAND));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterUv));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setUv",
                    "(FF)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(lAfterUv);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, empty));

            // if ((flags & 4) == 0) target.setUv1(0, 10); // OverlayTexture.NO_OVERLAY
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_4));
            helper.instructions.add(new InsnNode(Opcodes.IAND));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterUv1));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
            helper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setUv1",
                    "(II)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(lAfterUv1);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, empty));

            // if ((flags & 8) == 0) target.setUv2(240, 240); // LightTexture.FULL_BRIGHT
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            helper.instructions.add(new InsnNode(Opcodes.IAND));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterUv2));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 240));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 240));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setUv2",
                    "(II)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(lAfterUv2);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, empty));

            // target.setUv3(0.0f, 0.0f); // safe no-op unless VertexFormat includes UV3
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setUv3",
                    "(FF)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));

            // if ((flags & 16) == 0) target.setNormal(0.0f, 1.0f, 0.0f);
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            helper.instructions.add(new InsnNode(Opcodes.IAND));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterNormal));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_1));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_0));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setNormal",
                    "(FFF)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(lAfterNormal);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, empty));

            // if ((flags & 32) == 0) target.setLineWidth(1.0f);
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 32));
            helper.instructions.add(new InsnNode(Opcodes.IAND));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterLineWidth));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.FCONST_1));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, VERTEX_CONSUMER, "setLineWidth",
                    "(F)" + VERTEX_CONSUMER_DESC, true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(lAfterLineWidth);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, empty));

            helper.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(helper);
        }

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    static boolean patchMantleFluid(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("tryTransfer".equals(m.name) && TRY_TRANSFER_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing FluidTransferHelper.tryTransfer(ResourceHandler, ResourceHandler, int)");
        }

        VarInsnNode movedStore = null;
        VarInsnNode movedLoad = null;
        JumpInsnNode isEmptyJump = null;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && MOVE_FIRST_OWNER.equals(mi.owner)
                    && "moveFirst".equals(mi.name)) {
                AbstractInsnNode s = nextReal(mi.getNext());
                if (s instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    movedStore = vi;
                }
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && RESOURCE_STACK.equals(mi.owner)
                    && "isEmpty".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                AbstractInsnNode next = nextReal(mi.getNext());
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    movedLoad = vi;
                    isEmptyJump = ji;
                }
            }
        }
        if (movedStore == null || movedLoad == null || isEmptyJump == null || movedStore.var != movedLoad.var) {
            throw new IllegalStateException("Unexpected FluidTransferHelper.tryTransfer bytecode shape");
        }

        // Check if already guarded: `aload <var>; ifnull <closeLabel>` right after movedStore
        AbstractInsnNode afterStore1 = nextReal(movedStore.getNext());
        AbstractInsnNode afterStore2 = (afterStore1 != null) ? nextReal(afterStore1.getNext()) : null;
        boolean alreadyGuarded = (afterStore1 instanceof VarInsnNode vi
                && vi.getOpcode() == Opcodes.ALOAD
                && vi.var == movedStore.var
                && afterStore2 instanceof JumpInsnNode ji
                && ji.getOpcode() == Opcodes.IFNULL
                && ji.label == isEmptyJump.label);
        if (alreadyGuarded) {
            return false;
        }
        if (!apply) {
            return true;
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, movedStore.var));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, isEmptyJump.label));
        target.instructions.insert(movedStore, guard);

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected <pipe|vertex|mantle_fluid> <check|apply> <classFile>");
        }
        String kind = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        boolean changed;
        if ("pipe".equals(kind)) {
            changed = patchPipe(Path.of(args[2]), apply);
        } else if ("vertex".equals(kind)) {
            changed = patchVertex(Path.of(args[2]), apply);
        } else if ("mantle_fluid".equals(kind)) {
            changed = patchMantleFluid(Path.of(args[2]), apply);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }
        System.out.println(changed ? "1" : "0");
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs: list[str] = []
    if explicit:
        dirs.append(explicit)
    if os.environ.get("ASM_DIR"):
        dirs.append(os.environ["ASM_DIR"])
    dirs.extend(DEFAULT_ASM_DIRS)
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars: dict[str, Path] = {}
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        needed = ("core", "tree", "util", "analysis")
        if all(k in jars for k in needed):
            return os.pathsep.join(str(jars[k]) for k in needed)
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars (core/tree/util/analysis) in {dirs}")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("JAVAC") or shutil.which("javac")
    java = os.environ.get("JAVA") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    roots = [Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")]
    if os.environ.get("JAVA_HOME"):
        roots.insert(0, Path(os.environ["JAVA_HOME"]))
    for root in roots:
        if not root.is_dir():
            continue
        for bin_dir in [
            root / "bin",
            *sorted(root.glob("jdk-25*/bin"), reverse=True),
            *sorted(root.glob("jdk-21*/bin"), reverse=True),
        ]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchPipeMantleVertex.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def classify_jar(jar_path: Path) -> list[tuple[str, str]]:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return []
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            hits: list[tuple[str, str]] = []
            if PIPE_CLASS in names:
                hits.append(("pipe", PIPE_CLASS))
            if VERTEX_CLASS in names:
                hits.append(("vertex", VERTEX_CLASS))
            if MANTLE_FLUID_CLASS in names:
                hits.append(("mantle_fluid", MANTLE_FLUID_CLASS))
            return hits
    except zipfile.BadZipFile:
        return []


def collect_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str]]]]:
    out: list[tuple[Path, list[tuple[str, str]]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            hits = classify_jar(c)
            if hits:
                seen.add(rc)
                out.append((c, hits))
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, hits: list[tuple[str, str]], java: str, cp: str, apply: bool, tmp: Path) -> int:
    tag = abs(hash(str(jar_path))) % 1000000
    notes: list[str] = []
    replacements: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as z:
        for kind, entry in hits:
            cls_file = tmp / f"{kind}_{tag}.class"
            cls_file.write_bytes(z.read(entry))
            mode = "apply" if apply else "check"
            res = subprocess.run(
                [java, "-cp", cp, "PatchPipeMantleVertex", kind, mode, str(cls_file)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(f"PatchPipeMantleVertex({kind}) failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
            if int(res.stdout.strip()) == 1:
                notes.append(f"patch_{kind}")
                if apply:
                    replacements[entry] = cls_file.read_bytes()

    if not notes:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3o_pmv_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED or info.filename.lower().endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} ({', '.join(notes)})")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Create-Suite / Mantle jar path(s)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Create-Suite / Mantle jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3o_pmv_") as td:
            java, cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j, hits in targets:
                r = process_jar(j, hits, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
