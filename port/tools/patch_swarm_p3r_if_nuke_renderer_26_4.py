#!/usr/bin/env python3
"""p3r: Restore missing submitModel(...) calls in all 3 Industrial Foregoing EntityRenderers.

Root cause (verified via javap on Titanium-Suite-26.4.jar):
  All 3 Industrial Foregoing entity renderers bake their ``Model$Simple`` models and
  apply ``PoseStack`` rotations/translations/shake, then pop the pose (or leak it!)
  WITHOUT ever calling ``SubmitNodeCollector.submitModel(...)`` — rendering all 3
  entities 100% invisible on MC 26.4:
    1. ``InfinityNukeRenderer.submit``: missing submit of ``nukeModel`` /
       ``nukeModelArmed`` / ``nukeModelArmedBig`` (exploding pulses between armed & big).
    2. ``InfinityTridentRenderer.submit``: missing submit of ``tridentModel``.
    3. ``InfinityLauncherProjectileRenderer.submit``: missing submit of
       ``projectileModel`` AND missing ``poseStack.popPose()`` (PoseStack leak!).

Fix (pure OW2 ASM 9.x, explicit StackMapTables, COMPUTE_MAXS):
  - ``InfinityNukeRenderer``: inserts ``oalgo$submitNuke(...)`` right before
    ``poseStack.popPose()`` in ``submit(State, PoseStack, SubmitNodeCollector, CameraRenderState)``.
  - ``InfinityTridentRenderer``: inserts ``oalgo$submitTrident(...)`` right before
    ``poseStack.popPose()`` in ``submit(ThrownTridentRenderState, ...)``.
  - ``InfinityLauncherProjectileRenderer``: inserts ``oalgo$submitProjectile(...)``
    + ``poseStack.popPose()`` right before ``super.submit(...)``.

  All 3 use MC 26.4's public ``OrderedSubmitNodeCollector.submitModel(Model, Object,
  PoseStack, RenderType, int, int, int)`` with ``Unit.INSTANCE``, ``model.renderType(tex)``,
  ``state.lightCoords``, ``OverlayTexture.NO_OVERLAY``, and ``state.outlineColor``.
  Strictly disjoint from PR #167 text-alpha fixes in ``Titanium-Suite-26.4.jar``.

Usage:
  python -B patch_swarm_p3r_if_nuke_renderer_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3r_if_nuke_renderer_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

TARGET_JAR = "Titanium-Suite-26.4.jar"
NUKE_CLS = "com/buuz135/industrial/entity/client/InfinityNukeRenderer.class"
TRIDENT_CLS = "com/buuz135/industrial/entity/client/InfinityTridentRenderer.class"
LAUNCHER_CLS = "com/buuz135/industrial/entity/client/InfinityLauncherProjectileRenderer.class"

DEFAULT_ASM_DIRS = [
    os.environ.get("ASM_DIR", ""),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchP3rIfNukeRenderer implements Opcodes {
    static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    static final String COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String CAMERA = "net/minecraft/client/renderer/state/level/CameraRenderState";
    static final String ERS = "net/minecraft/client/renderer/entity/state/EntityRenderState";
    static final String TRIDENT_STATE = "net/minecraft/client/renderer/entity/state/ThrownTridentRenderState";
    static final String MODEL = "net/minecraft/client/model/Model";
    static final String RENDER_TYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String UNIT = "net/minecraft/util/Unit";
    static final String OVERLAY = "net/minecraft/client/renderer/texture/OverlayTexture";
    static final String ENTITY_RENDERER = "net/minecraft/client/renderer/entity/EntityRenderer";

    static final String SUBMIT_MODEL_DESC = "(L" + MODEL + ";Ljava/lang/Object;L" + POSE + ";L" + RENDER_TYPE + ";III)V";
    static final String SUPER_SUBMIT_DESC = "(L" + ERS + ";L" + POSE + ";L" + COLLECTOR + ";L" + CAMERA + ";)V";

    static final String NUKE_OWNER = "com/buuz135/industrial/entity/client/InfinityNukeRenderer";
    static final String NUKE_STATE = NUKE_OWNER + "$State";
    static final String NUKE_MODEL = "com/buuz135/industrial/entity/client/InfinityNukeModel";
    static final String NUKE_ARMED = "com/buuz135/industrial/entity/client/InfinityNukeModelArmed";

    static final String TRIDENT_OWNER = "com/buuz135/industrial/entity/client/InfinityTridentRenderer";
    static final String TRIDENT_MODEL = "com/buuz135/industrial/entity/client/InfinityTridentModel";

    static final String LAUNCHER_OWNER = "com/buuz135/industrial/entity/client/InfinityLauncherProjectileRenderer";
    static final String LAUNCHER_MODEL = "com/buuz135/industrial/entity/client/InfinityLauncherProjectileModel";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path p = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(p);
        byte[] patched = switch (mode) {
            case "nuke" -> patchNuke(orig);
            case "trident" -> patchSimpleEntity(orig, TRIDENT_OWNER, TRIDENT_MODEL, "tridentModel", "TRIDENT", "oalgo$submitTrident", false);
            case "launcher" -> patchSimpleEntity(orig, LAUNCHER_OWNER, LAUNCHER_MODEL, "projectileModel", "PROJECTILE", "oalgo$submitProjectile", true);
            default -> throw new IllegalArgumentException("unknown mode: " + mode);
        };
        boolean changed = !Arrays.equals(orig, patched);
        if (changed) {
            Files.write(p, patched);
        }
        System.out.println(changed ? "1" : "0");
    }

    static MethodNode findSubmit(ClassNode cn, String stateDesc) {
        String expected = "(L" + stateDesc + ";L" + POSE + ";L" + COLLECTOR + ";L" + CAMERA + ";)V";
        for (MethodNode mn : cn.methods) {
            if ("submit".equals(mn.name) && expected.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("submit" + expected + " not found in " + cn.name);
    }

    static byte[] patchNuke(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("oalgo$submitNuke".equals(mn.name)) {
                return raw;
            }
        }

        MethodNode submit = findSubmit(cn, NUKE_STATE);
        MethodInsnNode popNode = null;
        for (AbstractInsnNode insn = submit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKEVIRTUAL
                    && POSE.equals(min.owner)
                    && "popPose".equals(min.name)
                    && "()V".equals(min.desc)) {
                popNode = min;
                break;
            }
        }
        if (popNode == null) {
            throw new IllegalStateException("popPose() not found in InfinityNukeRenderer.submit");
        }

        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new VarInsnNode(ALOAD, 1));
        call.add(new VarInsnNode(ALOAD, 2));
        call.add(new VarInsnNode(ALOAD, 3));
        call.add(new MethodInsnNode(INVOKESTATIC, NUKE_OWNER, "oalgo$submitNuke",
                "(L" + NUKE_OWNER + ";L" + NUKE_STATE + ";L" + POSE + ";L" + COLLECTOR + ";)V", false));
        submit.instructions.insertBefore(popNode, call);

        // private static void oalgo$submitNuke(self, state, pose, collector)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$submitNuke",
                "(L" + NUKE_OWNER + ";L" + NUKE_STATE + ";L" + POSE + ";L" + COLLECTOR + ";)V", null, null);
        Label notExploding = new Label();
        Label useArmed = new Label();
        Label useIdle = new Label();
        Label doSubmit = new Label();
        h.visitCode();
        // Model m;
        // if (state.exploding) { m = ((state.ticksExploding / 2) % 2 == 0) ? self.nukeModelArmedBig : self.nukeModelArmed; }
        // else if (state.armed) { m = self.nukeModelArmed; }
        // else { m = self.nukeModel; }
        h.visitVarInsn(ALOAD, 1);
        h.visitFieldInsn(GETFIELD, NUKE_STATE, "exploding", "Z");
        h.visitJumpInsn(IFEQ, notExploding);
        h.visitVarInsn(ALOAD, 1);
        h.visitFieldInsn(GETFIELD, NUKE_STATE, "ticksExploding", "I");
        h.visitInsn(ICONST_2);
        h.visitInsn(IDIV);
        h.visitInsn(ICONST_2);
        h.visitInsn(IREM);
        h.visitJumpInsn(IFNE, useArmed);
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, NUKE_OWNER, "nukeModelArmedBig", "L" + NUKE_ARMED + ";");
        h.visitJumpInsn(GOTO, doSubmit);

        h.visitLabel(notExploding);
        h.visitFrame(F_SAME, 0, null, 0, null);
        h.visitVarInsn(ALOAD, 1);
        h.visitFieldInsn(GETFIELD, NUKE_STATE, "armed", "Z");
        h.visitJumpInsn(IFEQ, useIdle);

        h.visitLabel(useArmed);
        h.visitFrame(F_SAME, 0, null, 0, null);
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, NUKE_OWNER, "nukeModelArmed", "L" + NUKE_ARMED + ";");
        h.visitJumpInsn(GOTO, doSubmit);

        h.visitLabel(useIdle);
        h.visitFrame(F_SAME, 0, null, 0, null);
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, NUKE_OWNER, "nukeModel", "L" + NUKE_MODEL + ";");

        h.visitLabel(doSubmit);
        h.visitFrame(F_SAME1, 0, null, 1, new Object[]{MODEL});
        h.visitVarInsn(ASTORE, 4);
        emitSubmitModelCall(h, 4, NUKE_OWNER, "NUKE", 1, 2, 3);
        h.visitInsn(RETURN);
        h.visitEnd();
        cn.methods.add(h);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] patchSimpleEntity(byte[] raw, String owner, String modelCls, String modelField,
                                    String texField, String helperName, boolean addPopPose) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (helperName.equals(mn.name)) {
                return raw;
            }
        }

        MethodNode submit = findSubmit(cn, TRIDENT_STATE);
        AbstractInsnNode anchor = null;
        if (addPopPose) {
            // Anchor before `aload 0; aload 1; aload 2; aload 3; aload 4; invokespecial EntityRenderer.submit`
            for (AbstractInsnNode insn = submit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESPECIAL
                        && ENTITY_RENDERER.equals(min.owner)
                        && "submit".equals(min.name)
                        && SUPER_SUBMIT_DESC.equals(min.desc)) {
                    // Walk back 5 ALOADs
                    AbstractInsnNode a = min;
                    for (int k = 0; k < 5 && a != null; k++) {
                        a = a.getPrevious();
                        while (a != null && a.getOpcode() < 0) a = a.getPrevious();
                    }
                    anchor = a;
                    break;
                }
            }
        } else {
            for (AbstractInsnNode insn = submit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKEVIRTUAL
                        && POSE.equals(min.owner)
                        && "popPose".equals(min.name)
                        && "()V".equals(min.desc)) {
                    anchor = insn;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("insertion anchor not found in " + owner + ".submit");
        }

        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new VarInsnNode(ALOAD, 1));
        call.add(new VarInsnNode(ALOAD, 2));
        call.add(new VarInsnNode(ALOAD, 3));
        call.add(new MethodInsnNode(INVOKESTATIC, owner, helperName,
                "(L" + owner + ";L" + TRIDENT_STATE + ";L" + POSE + ";L" + COLLECTOR + ";)V", false));
        if (addPopPose) {
            call.add(new VarInsnNode(ALOAD, 2));
            call.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "popPose", "()V", false));
        }
        submit.instructions.insertBefore(anchor, call);

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName,
                "(L" + owner + ";L" + TRIDENT_STATE + ";L" + POSE + ";L" + COLLECTOR + ";)V", null, null);
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, owner, modelField, "L" + modelCls + ";");
        h.visitVarInsn(ASTORE, 4);
        emitSubmitModelCall(h, 4, owner, texField, 1, 2, 3);
        h.visitInsn(RETURN);
        h.visitEnd();
        cn.methods.add(h);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static void emitSubmitModelCall(MethodNode h, int modelSlot, String texOwner, String texField,
                                    int stateSlot, int poseSlot, int collectorSlot) {
        // collector.submitModel(model, Unit.INSTANCE, pose, model.renderType(TEX), state.lightCoords, OverlayTexture.NO_OVERLAY, state.outlineColor);
        h.visitVarInsn(ALOAD, collectorSlot);
        h.visitVarInsn(ALOAD, modelSlot);
        h.visitFieldInsn(GETSTATIC, UNIT, "INSTANCE", "L" + UNIT + ";");
        h.visitVarInsn(ALOAD, poseSlot);
        h.visitVarInsn(ALOAD, modelSlot);
        h.visitFieldInsn(GETSTATIC, texOwner, texField, "L" + IDENTIFIER + ";");
        h.visitMethodInsn(INVOKEVIRTUAL, MODEL, "renderType", "(L" + IDENTIFIER + ";)L" + RENDER_TYPE + ";", false);
        h.visitVarInsn(ALOAD, stateSlot);
        h.visitFieldInsn(GETFIELD, ERS, "lightCoords", "I");
        h.visitFieldInsn(GETSTATIC, OVERLAY, "NO_OVERLAY", "I");
        h.visitVarInsn(ALOAD, stateSlot);
        h.visitFieldInsn(GETFIELD, ERS, "outlineColor", "I");
        h.visitMethodInsn(INVOKEINTERFACE, COLLECTOR, "submitModel", SUBMIT_MODEL_DESC, true);
    }
}
"""


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        if any("asm-" in os.path.basename(j) and "tree" not in os.path.basename(j) for j in jars) and any(
            "asm-tree-" in os.path.basename(j) for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm + asm-tree) not found; pass --asm-dir or set ASM_DIR (searched {dirs})")


def compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchP3rIfNukeRenderer.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)


def run_asm(tmp: Path, asm_cp: str, mode: str, raw: bytes) -> tuple[bytes, bool]:
    cls_file = tmp / f"{mode}.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3rIfNukeRenderer", mode, str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed ({mode}):\n{res.stdout}\n{res.stderr}")
    changed = res.stdout.strip() == "1"
    return (cls_file.read_bytes() if changed else raw), changed


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3r_if_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=ENTRY_TIME)
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
        with zipfile.ZipFile(tmp_jar, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"corrupt zip entry {bad} in {tmp_jar}")
        for attempt in range(5):
            try:
                os.replace(tmp_jar, jar_path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.5)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == TARGET_JAR:
            found.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                found.append(cand)
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"[p3r-if] no {TARGET_JAR} found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        for jar_path in targets:
            repls: dict[str, bytes] = {}
            with zipfile.ZipFile(jar_path, "r") as zf:
                for m, cls in (("nuke", NUKE_CLS), ("trident", TRIDENT_CLS), ("launcher", LAUNCHER_CLS)):
                    raw = zf.read(cls)
                    patched, changed = run_asm(tmp, asm_cp, m, raw)
                    if changed:
                        repls[cls] = patched
            if repls and args.apply:
                rewrite_jar(jar_path, repls)
            status = "PATCHED" if (repls and args.apply) else ("PENDING" if repls else "OK")
            print(f"[p3r-if] {jar_path.name} ({len(repls)}/3 entity renderers): {status}")
            pending |= bool(repls)

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
