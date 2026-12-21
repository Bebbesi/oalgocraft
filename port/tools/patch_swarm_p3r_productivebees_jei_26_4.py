#!/usr/bin/env python3
"""p3r: Fix blank Productive Bees JEI icons in MC 26.4 (GuiGraphicsExtractor.entity pose).

Root cause (verified via javap on MC 26.4 + productivebees-26.4-13.13.0.jar):
  ``BeeIngredientRenderer.render(GuiGraphicsExtractor, BeeIngredient)`` calls
  ``BeeRenderer.render(gfx, 0, 0, ingredient, mc)``, which calls
  ``gfx.entity(state, scale, translation, rotation, cameraAngle, x, y, x + 16, y + 16)``
  with raw ``(0, 0, 16, 16)``.
  In MC 26.4, ``GuiGraphicsExtractor.entity(...)`` passes those coordinates straight
  into ``new GuiEntityRenderState(...)`` WITHOUT multiplying by ``gfx.pose()``.
  Because JEI positions each ingredient slot via ``gfx.pose().translate(slotX, slotY)``,
  every bee in JEI was drawn off-slot at screen ``(0, 0, 16, 16)`` instead of inside
  its slot!

Fix (single surgical ASM patch on ``BeeRenderer.class`` in ``productivebees-26.4-13.13.0.jar``):
  Route ``GuiGraphicsExtractor.entity(...)`` inside ``BeeRenderer.render(...)`` through
  ``oalgo$entityWithPose(...)``, which transforms ``(x0, y0)`` and ``(x1, y1)`` through
  ``gfx.pose().transformPosition(...)`` and scales ``scale`` proportionally if ``pose``
  contains a non-unit scale.
    - When ``pose`` is identity (direct screen-space callers): coordinates & scale are
      100% unchanged.
    - When ``pose`` is translated/scaled (JEI ingredient list, bookmarks, recipe slots):
      bees render pixel-exact inside every slot.

Usage:
  python -B patch_swarm_p3r_productivebees_jei_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3r_productivebees_jei_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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

TARGET_JAR = "productivebees-26.4-13.13.0.jar"
TARGET_CLS = "cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer.class"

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

public final class PatchP3rProductiveBeesJei implements Opcodes {
    static final String OWNER = "cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer";
    static final String GFX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String ERS = "net/minecraft/client/renderer/entity/state/EntityRenderState";
    static final String VEC3FC = "org/joml/Vector3fc";
    static final String QUATFC = "org/joml/Quaternionfc";
    static final String VEC2F = "org/joml/Vector2f";
    static final String MAT_STACK = "org/joml/Matrix3x2fStack";
    static final String ENTITY_DESC = "(L" + ERS + ";FL" + VEC3FC + ";L" + QUATFC + ";L" + QUATFC + ";IIII)V";
    static final String HELPER_NAME = "oalgo$entityWithPose";
    static final String HELPER_DESC = "(L" + GFX + ";L" + ERS + ";FL" + VEC3FC + ";L" + QUATFC + ";L" + QUATFC + ";IIII)V";

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        byte[] orig = Files.readAllBytes(p);
        byte[] patched = patch(orig);
        boolean changed = !Arrays.equals(orig, patched);
        if (changed) {
            Files.write(p, patched);
        }
        System.out.println(changed ? "1" : "0");
    }

    static byte[] patch(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        for (MethodNode mn : cn.methods) {
            if (HELPER_NAME.equals(mn.name)) {
                return raw; // already patched
            }
        }

        MethodNode render = null;
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name)
                    && mn.desc.equals("(L" + GFX + ";IILcy/jdkdigital/productivebees/common/crafting/ingredient/BeeIngredient;Lnet/minecraft/client/Minecraft;)V")) {
                render = mn;
                break;
            }
        }
        if (render == null) {
            throw new IllegalStateException("BeeRenderer.render(GuiGraphicsExtractor, int, int, BeeIngredient, Minecraft) not found");
        }

        int replaced = 0;
        for (AbstractInsnNode insn : render.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKEVIRTUAL
                    && GFX.equals(min.owner)
                    && "entity".equals(min.name)
                    && ENTITY_DESC.equals(min.desc)) {
                render.instructions.set(min, new MethodInsnNode(INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("expected 1 GuiGraphicsExtractor.entity call, found " + replaced);
        }

        // Emit:
        //   private static void oalgo$entityWithPose(
        //       GuiGraphicsExtractor gfx, EntityRenderState state, float scale,
        //       Vector3fc translation, Quaternionfc rotation, Quaternionfc cameraAngle,
        //       int x0, int y0, int x1, int y1)
        // Locals:
        //   0=gfx, 1=state, 2=scale(F), 3=trans, 4=rot, 5=cam,
        //   6=x0(I), 7=y0(I), 8=x1(I), 9=y1(I),
        //   10=pose, 11=p0, 12=p1, 13=sx(F)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, HELPER_NAME, HELPER_DESC, null, null);
        Label callGfx = new Label();
        Label updateCoords = new Label();
        h.visitCode();

        // Matrix3x2fStack pose = gfx.pose();
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, GFX, "pose", "()L" + MAT_STACK + ";", false);
        h.visitVarInsn(ASTORE, 10);
        // if (pose == null) goto callGfx;
        h.visitVarInsn(ALOAD, 10);
        h.visitJumpInsn(IFNULL, callGfx);

        // Vector2f p0 = pose.transformPosition((float) x0, (float) y0, new Vector2f());
        h.visitVarInsn(ALOAD, 10);
        h.visitVarInsn(ILOAD, 6);
        h.visitInsn(I2F);
        h.visitVarInsn(ILOAD, 7);
        h.visitInsn(I2F);
        h.visitTypeInsn(NEW, VEC2F);
        h.visitInsn(DUP);
        h.visitMethodInsn(INVOKESPECIAL, VEC2F, "<init>", "()V", false);
        h.visitMethodInsn(INVOKEVIRTUAL, MAT_STACK, "transformPosition", "(FFL" + VEC2F + ";)L" + VEC2F + ";", false);
        h.visitVarInsn(ASTORE, 11);

        // Vector2f p1 = pose.transformPosition((float) x1, (float) y1, new Vector2f());
        h.visitVarInsn(ALOAD, 10);
        h.visitVarInsn(ILOAD, 8);
        h.visitInsn(I2F);
        h.visitVarInsn(ILOAD, 9);
        h.visitInsn(I2F);
        h.visitTypeInsn(NEW, VEC2F);
        h.visitInsn(DUP);
        h.visitMethodInsn(INVOKESPECIAL, VEC2F, "<init>", "()V", false);
        h.visitMethodInsn(INVOKEVIRTUAL, MAT_STACK, "transformPosition", "(FFL" + VEC2F + ";)L" + VEC2F + ";", false);
        h.visitVarInsn(ASTORE, 12);

        // float sx = Math.abs(p1.x - p0.x) / (float) Math.max(1, x1 - x0);
        h.visitVarInsn(ALOAD, 12);
        h.visitFieldInsn(GETFIELD, VEC2F, "x", "F");
        h.visitVarInsn(ALOAD, 11);
        h.visitFieldInsn(GETFIELD, VEC2F, "x", "F");
        h.visitInsn(FSUB);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false);
        h.visitInsn(ICONST_1);
        h.visitVarInsn(ILOAD, 8);
        h.visitVarInsn(ILOAD, 6);
        h.visitInsn(ISUB);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        h.visitInsn(I2F);
        h.visitInsn(FDIV);
        h.visitVarInsn(FSTORE, 13);

        // if (sx > 0.0f && Math.abs(sx - 1.0f) > 1.0e-4f) scale *= sx;
        h.visitVarInsn(FLOAD, 13);
        h.visitInsn(FCONST_0);
        h.visitInsn(FCMPL);
        h.visitJumpInsn(IFLE, updateCoords);
        h.visitVarInsn(FLOAD, 13);
        h.visitInsn(FCONST_1);
        h.visitInsn(FSUB);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false);
        h.visitLdcInsn(1.0e-4f);
        h.visitInsn(FCMPL);
        h.visitJumpInsn(IFLE, updateCoords);
        h.visitVarInsn(FLOAD, 2);
        h.visitVarInsn(FLOAD, 13);
        h.visitInsn(FMUL);
        h.visitVarInsn(FSTORE, 2);

        // x0 = Math.round(p0.x); y0 = Math.round(p0.y); x1 = Math.round(p1.x); y1 = Math.round(p1.y);
        h.visitLabel(updateCoords);
        h.visitFrame(F_FULL, 14, new Object[]{
            GFX, ERS, FLOAT, VEC3FC, QUATFC, QUATFC, INTEGER, INTEGER, INTEGER, INTEGER,
            MAT_STACK, VEC2F, VEC2F, FLOAT
        }, 0, new Object[]{});
        h.visitVarInsn(ALOAD, 11);
        h.visitFieldInsn(GETFIELD, VEC2F, "x", "F");
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "round", "(F)I", false);
        h.visitVarInsn(ISTORE, 6);
        h.visitVarInsn(ALOAD, 11);
        h.visitFieldInsn(GETFIELD, VEC2F, "y", "F");
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "round", "(F)I", false);
        h.visitVarInsn(ISTORE, 7);
        h.visitVarInsn(ALOAD, 12);
        h.visitFieldInsn(GETFIELD, VEC2F, "x", "F");
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "round", "(F)I", false);
        h.visitVarInsn(ISTORE, 8);
        h.visitVarInsn(ALOAD, 12);
        h.visitFieldInsn(GETFIELD, VEC2F, "y", "F");
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "round", "(F)I", false);
        h.visitVarInsn(ISTORE, 9);

        // gfx.entity(state, scale, trans, rot, cam, x0, y0, x1, y1);
        h.visitLabel(callGfx);
        h.visitFrame(F_FULL, 10, new Object[]{
            GFX, ERS, FLOAT, VEC3FC, QUATFC, QUATFC, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[]{});
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        h.visitVarInsn(FLOAD, 2);
        h.visitVarInsn(ALOAD, 3);
        h.visitVarInsn(ALOAD, 4);
        h.visitVarInsn(ALOAD, 5);
        h.visitVarInsn(ILOAD, 6);
        h.visitVarInsn(ILOAD, 7);
        h.visitVarInsn(ILOAD, 8);
        h.visitVarInsn(ILOAD, 9);
        h.visitMethodInsn(INVOKEVIRTUAL, GFX, "entity", ENTITY_DESC, false);
        h.visitInsn(RETURN);
        h.visitEnd();
        cn.methods.add(h);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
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
    src = tmp / "PatchP3rProductiveBeesJei.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)


def run_asm(tmp: Path, asm_cp: str, raw: bytes) -> tuple[bytes, bool]:
    cls_file = tmp / "BeeRenderer.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3rProductiveBeesJei", str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed:\n{res.stdout}\n{res.stderr}")
    changed = res.stdout.strip() == "1"
    return (cls_file.read_bytes() if changed else raw), changed


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3r_tmp")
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
        print(f"[p3r-pb] no {TARGET_JAR} found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        for jar_path in targets:
            with zipfile.ZipFile(jar_path, "r") as zf:
                raw = zf.read(TARGET_CLS)
            patched, changed = run_asm(tmp, asm_cp, raw)
            if changed and args.apply:
                rewrite_jar(jar_path, {TARGET_CLS: patched})
            status = "PATCHED" if (changed and args.apply) else ("PENDING" if changed else "OK")
            print(f"[p3r-pb] {jar_path.name} BeeRenderer.oalgo$entityWithPose: {status}")
            pending |= changed

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
