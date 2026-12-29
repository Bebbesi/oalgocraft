#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar.

Fixes invisible moving Create contraptions (and 7 sibling Create/addon renderers)
caused by missing `CreateSubmitNodeBufferSource.flush()` calls before returning
from MC 26.4 `SubmitNodeCollector`-based render methods:

1. `com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer.submit`:
   flushes `CreateSubmitNodeBufferSource` before `ContraptionMatrices.clear()`.
2. `com/simibubi/create/content/trains/entity/CarriageContraptionEntityRenderer.submit`:
   flushes `CreateSubmitNodeBufferSource` after `Couple.forEach(...)` bogey rendering.
3. `com/simibubi/create/content/equipment/armor/BacktankArmorLayer.submit`:
   flushes `CreateSubmitNodeBufferSource` after final `renderInto(...)` before `popPose()`.
4. `com/simibubi/create/content/equipment/armor/CardboardArmorHandlerClient.playerRendersAsBoxWhenSneaking`:
   captures stack-passed `CreateSubmitNodeBufferSource` into a fresh local and flushes
   it immediately after `PackageRenderer.renderBox(...)` before `popPose()`.
5. `com/simibubi/create/content/equipment/blueprint/BlueprintRenderer.submit`:
   flushes `CreateSubmitNodeBufferSource` after `CreateSuperByteBuffer.renderInto(...)`.
6. `com/simibubi/create/content/equipment/hats/CreateHatArmorLayer.submit`:
   flushes `CreateSubmitNodeBufferSource` after `renderInto(...)` before `popPose()`.
7. `com/simibubi/create/content/logistics/box/PackageRenderer.submit`:
   captures stack-passed `CreateSubmitNodeBufferSource` into a fresh local and flushes
   it immediately after `PackageRenderer.renderBox(...)` (inside the non-null branch).
8. `com/jesz/createdieselgenerators/content/turret/TurretOperatorHatLayer.submit`:
   flushes `CreateSubmitNodeBufferSource` after `renderInto(...)` before `popPose()`.

Invariants enforced:
- OW2 ASM `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
- Zero branches added, zero `StackMapTable` frame mutations required.
- `CheckClassAdapter`, `BasicVerifier`, `max_major <= 69`, and binary duplicate-member checks.
- Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips `.SF/.RSA/.DSA/.EC`.

Usage:
  python port/tools/patch_create_contraption_flush_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_create_contraption_flush_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")

TARGET_CLASSES = (
    "com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer.class",
    "com/simibubi/create/content/trains/entity/CarriageContraptionEntityRenderer.class",
    "com/simibubi/create/content/equipment/armor/BacktankArmorLayer.class",
    "com/simibubi/create/content/equipment/armor/CardboardArmorHandlerClient.class",
    "com/simibubi/create/content/equipment/blueprint/BlueprintRenderer.class",
    "com/simibubi/create/content/equipment/hats/CreateHatArmorLayer.class",
    "com/simibubi/create/content/logistics/box/PackageRenderer.class",
    "com/jesz/createdieselgenerators/content/turret/TurretOperatorHatLayer.class",
)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class PatchCreateContraptionFlush {
    static final String BUF_SRC = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource";
    static final String BUF_CTOR_DESC =
        "(Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";
    static final String SUPER_BUF = "com/simibubi/create/foundation/render/CreateSuperByteBuffer";
    static final String RENDER_INTO_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V";
    static final String PKG_RENDERER = "com/simibubi/create/content/logistics/box/PackageRenderer";
    static final String RENDER_BOX_DESC =
        "(IFLcom/mojang/blaze3d/vertex/PoseStack;Lcom/simibubi/create/foundation/render/MultiBufferSource;ILdev/engine_room/flywheel/lib/model/baked/PartialModel;)V";

    static final String CONTRAPTION_SUBMIT_DESC =
        "(Lcom/simibubi/create/content/contraptions/render/ContraptionEntityRenderer$ContraptionRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";
    static final String LAYER_SUBMIT_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;FF)V";
    static final String BLUEPRINT_SUBMIT_DESC =
        "(Lcom/simibubi/create/content/equipment/blueprint/BlueprintRenderer$BlueprintRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";
    static final String PACKAGE_SUBMIT_DESC =
        "(Lcom/simibubi/create/content/logistics/box/PackageRenderer$PackageRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";
    static final String CARDBOARD_DESC =
        "(Lnet/neoforged/neoforge/client/event/RenderPlayerEvent$Pre;)V";

    static final List<String> TARGETS = List.of(
        "com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer",
        "com/simibubi/create/content/trains/entity/CarriageContraptionEntityRenderer",
        "com/simibubi/create/content/equipment/armor/BacktankArmorLayer",
        "com/simibubi/create/content/equipment/armor/CardboardArmorHandlerClient",
        "com/simibubi/create/content/equipment/blueprint/BlueprintRenderer",
        "com/simibubi/create/content/equipment/hats/CreateHatArmorLayer",
        "com/simibubi/create/content/logistics/box/PackageRenderer",
        "com/jesz/createdieselgenerators/content/turret/TurretOperatorHatLayer"
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchCreateContraptionFlush <check|apply> <in_dir> <out_dir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int patched = 0;
        int already = 0;
        int rejected = 0;

        for (String cls : TARGETS) {
            Path p = inDir.resolve(cls + ".class");
            if (!Files.exists(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(p);
            byte[] out = transformClass(cls, raw);
            if (out == null) {
                already++;
            } else {
                try {
                    verifyClassBytes(cls, out);
                } catch (Throwable t) {
                    rejected++;
                    System.err.println("VERIFIER_REJECTED " + cls + ": " + t);
                    t.printStackTrace(System.err);
                    continue;
                }
                patched++;
                if (apply) {
                    Path dest = outDir.resolve(cls + ".class");
                    Files.createDirectories(dest.getParent());
                    Files.write(dest, out);
                }
            }
        }

        System.out.printf(
            "ASM_CREATE_FLUSH mode=%s patched=%d already=%d rejected=%d%n",
            mode, patched, already, rejected
        );
        if (rejected > 0) System.exit(2);
        if (!apply && patched > 0) System.exit(1);
    }

    static byte[] transformClass(String clsName, byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: read with 0 (never EXPAND_FRAMES)
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + clsName + " (" + (cn.version & 0xFFFF) + ")");
        }

        boolean changed = switch (clsName) {
            case "com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer" ->
                flushLocalAfterCall(cn, "submit", CONTRAPTION_SUBMIT_DESC,
                    "com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer",
                    "renderActors", null, true);
            case "com/simibubi/create/content/trains/entity/CarriageContraptionEntityRenderer" ->
                flushLocalAfterCall(cn, "submit", CONTRAPTION_SUBMIT_DESC,
                    "net/createmod/catnip/api/data/Couple",
                    "forEach", "(Ljava/util/function/Consumer;)V", true);
            case "com/simibubi/create/content/equipment/armor/BacktankArmorLayer" ->
                flushLocalAfterCall(cn, "submit", LAYER_SUBMIT_DESC,
                    SUPER_BUF, "renderInto", RENDER_INTO_DESC, true);
            case "com/simibubi/create/content/equipment/armor/CardboardArmorHandlerClient" ->
                flushStackPassedAfterRenderBox(cn, "playerRendersAsBoxWhenSneaking", CARDBOARD_DESC);
            case "com/simibubi/create/content/equipment/blueprint/BlueprintRenderer" ->
                flushLocalAfterCall(cn, "submit", BLUEPRINT_SUBMIT_DESC,
                    SUPER_BUF, "renderInto", RENDER_INTO_DESC, true);
            case "com/simibubi/create/content/equipment/hats/CreateHatArmorLayer" ->
                flushLocalAfterCall(cn, "submit", LAYER_SUBMIT_DESC,
                    SUPER_BUF, "renderInto", RENDER_INTO_DESC, true);
            case "com/simibubi/create/content/logistics/box/PackageRenderer" ->
                flushStackPassedAfterRenderBox(cn, "submit", PACKAGE_SUBMIT_DESC);
            case "com/jesz/createdieselgenerators/content/turret/TurretOperatorHatLayer" ->
                flushLocalAfterCall(cn, "submit", LAYER_SUBMIT_DESC,
                    SUPER_BUF, "renderInto", RENDER_INTO_DESC, true);
            default -> throw new IllegalStateException("Unexpected target: " + clsName);
        };

        if (!changed) return null;

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasFlushCall(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && BUF_SRC.equals(mi.owner)
                && "flush".equals(mi.name)
                && "()V".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getNext();
        }
        return p;
    }

    static MethodInsnNode findSingleBufCtor(ClassNode cn, MethodNode mn) {
        MethodInsnNode found = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && BUF_SRC.equals(mi.owner)
                && "<init>".equals(mi.name)
                && BUF_CTOR_DESC.equals(mi.desc)) {
                if (found != null) {
                    throw new IllegalStateException("Multiple CreateSubmitNodeBufferSource.<init> in " + cn.name + "." + mn.name);
                }
                found = mi;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing CreateSubmitNodeBufferSource.<init> in " + cn.name + "." + mn.name);
        }
        return found;
    }

    static boolean flushLocalAfterCall(
            ClassNode cn, String methodName, String methodDesc,
            String callOwner, String callName, String callDesc, boolean useLastMatch) {
        MethodNode mn = reqMethod(cn, methodName, methodDesc);
        if (hasFlushCall(mn)) return false;

        MethodInsnNode ctor = findSingleBufCtor(cn, mn);
        AbstractInsnNode afterCtor = nextReal(ctor);
        if (!(afterCtor instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ASTORE) {
            throw new IllegalStateException("Expected ASTORE after BufferSource.<init> in " + cn.name + "." + methodName);
        }
        int bufLocal = vi.var;

        MethodInsnNode anchor = null;
        for (AbstractInsnNode n = afterCtor.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && callOwner.equals(mi.owner)
                && callName.equals(mi.name)
                && (callDesc == null || callDesc.equals(mi.desc))) {
                anchor = mi;
                if (!useLastMatch) break;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing anchor " + callOwner + "." + callName + " in " + cn.name + "." + methodName);
        }

        InsnList flushInsns = new InsnList();
        flushInsns.add(new VarInsnNode(Opcodes.ALOAD, bufLocal));
        flushInsns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUF_SRC, "flush", "()V", false));
        mn.instructions.insert(anchor, flushInsns);
        return true;
    }

    static boolean flushStackPassedAfterRenderBox(ClassNode cn, String methodName, String methodDesc) {
        MethodNode mn = reqMethod(cn, methodName, methodDesc);
        if (hasFlushCall(mn)) return false;

        MethodInsnNode ctor = findSingleBufCtor(cn, mn);
        MethodInsnNode renderBox = null;
        for (AbstractInsnNode n = ctor.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && PKG_RENDERER.equals(mi.owner)
                && "renderBox".equals(mi.name)
                && RENDER_BOX_DESC.equals(mi.desc)) {
                renderBox = mi;
                break;
            }
        }
        if (renderBox == null) {
            throw new IllegalStateException("Missing PackageRenderer.renderBox call in " + cn.name + "." + methodName);
        }

        int freshSlot = mn.maxLocals;
        mn.maxLocals = freshSlot + 1;

        InsnList save = new InsnList();
        save.add(new InsnNode(Opcodes.DUP));
        save.add(new VarInsnNode(Opcodes.ASTORE, freshSlot));
        mn.instructions.insert(ctor, save);

        // Insert directly after renderBox (strictly before any subsequent branch-target LabelNode/FrameNode)
        InsnList flush = new InsnList();
        flush.add(new VarInsnNode(Opcodes.ALOAD, freshSlot));
        flush.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUF_SRC, "flush", "()V", false));
        mn.instructions.insert(renderBox, flush);
        return true;
    }

    static void verifyClassBytes(String clsName, byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), 0);
        if ((chk.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + (chk.version & 0xFFFF));
        }
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : chk.methods) {
            if (!seenMethods.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + ":" + mn.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions != null && mn.instructions.size() > 0) {
                analyzer.analyze(chk.name, mn);
            }
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def run_patch(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_create_flush_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"ERROR: missing target class {rel} in {jar_path}", file=sys.stderr)
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        src = wd / "PatchCreateContraptionFlush.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
        cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
        mode = "apply" if apply else "check"
        proc = subprocess.run(
            [java, "-cp", cp, "PatchCreateContraptionFlush", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if proc.returncode == 2:
            return 2

        pending = proc.returncode != 0
        if not apply:
            print(f"CHECK {jar_path.name}: {'PENDING' if pending else 'APPLIED'}")
            return 1 if pending else 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if not replacements:
            print(f"APPLY {jar_path.name}: ALREADY_APPLIED sha256={sha256_file(jar_path)}")
            return 0

        tmp_jar = jar_path.with_name(jar_path.name + ".flush_tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
                tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    fn = info.filename
                    fn_low = fn.lower()
                    if fn in seen:
                        continue
                    if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                        continue
                    seen.add(fn)
                    if fn in replacements:
                        data = replacements[fn]
                        dt = FIXED_ZIP_TIME
                        compress = zipfile.ZIP_DEFLATED
                    else:
                        data = zin.read(fn)
                        dt = info.date_time
                        compress = (
                            zipfile.ZIP_STORED
                            if (info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")))
                            else info.compress_type
                        )
                    out_info = zipfile.ZipInfo(fn, date_time=dt)
                    out_info.compress_type = compress
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    zout.writestr(out_info, data, compress_type=compress)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            tmp_jar.unlink(missing_ok=True)

        print(
            f"APPLY {jar_path.name}: PATCHED (replaced={len(replacements)}) "
            f"sha256={sha256_file(jar_path)}"
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="OalgoCraft MC 26.4 Create-Suite missing CreateSubmitNodeBufferSource.flush() fix."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is applied (read-only, exit 0 iff applied)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    args = parser.parse_args()

    target = resolve_jar(Path(args.check or args.apply))
    return run_patch(target, apply=bool(args.apply), asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
