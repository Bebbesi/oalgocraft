#!/usr/bin/env python3
"""p3q: Fix invisible createdieselgenerators:lighter item (MC 26.4).

Root cause (verified live on nerv in #702 + javap):
  Unlike ``create:wrench`` (which renders ``customRenderedItemModel.getOriginalModel()``
  via PR #166's ``renderInnerItemModel``), ``LighterItemRenderer.render(...)`` ONLY calls
  ``PartialItemModelRenderer.render(lighterModel.get(), light)`` using a Flywheel
  ``PartialModel`` baked as a ``BlockStateModel``.
  Because ``assets/createdieselgenerators/models/item/lighter*.json`` all use
  ``"parent": "minecraft:item/generated"`` (2D item template with no block ``elements``),
  the baked ``BlockStateModel`` produces empty parts/quads, rendering the lighter 100%
  invisible in hotbar slots, inventory, JEI, and first-person hand.

Fix (single surgical ASM patch on ``LighterItemRenderer.class`` in ``Create-Suite-26.4.jar``):
  Route all 6 ``PartialItemModelRenderer.render(BlockStateModel, int)`` call sites in
  ``LighterItemRenderer.render(...)`` through a private static helper
  ``oalgo$renderLighterOrOriginal(renderer, bsm, light, customModel, forceOriginal)``:
    - When ``forceOriginal`` is true (default ``STANDARD`` + ``CLOSED`` state), or when
      ``bsm == null`` or ``bsm.collectParts(RandomSource.create(), new ArrayList<>())``
      produces no parts, render ``customModel.getOriginalModel()`` via PR #166's verified
      ``renderInnerItemModel`` path.
    - Otherwise (custom 3D skin / non-empty ``PartialModel``), render ``bsm`` directly.
  Strictly disjoint from PRs #162, #163, #165, #166, and #169.

Usage:
  python -B patch_swarm_p3q_cdg_lighter_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3q_cdg_lighter_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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

CREATE_SUITE_JAR = "Create-Suite-26.4.jar"
TARGET_CLS = "com/jesz/createdieselgenerators/content/tools/lighter/LighterItemRenderer.class"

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

public final class PatchP3qCdgLighter implements Opcodes {
    static final String OWNER = "com/jesz/createdieselgenerators/content/tools/lighter/LighterItemRenderer";
    static final String PARTIAL_RENDERER = "com/simibubi/create/foundation/item/render/PartialItemModelRenderer";
    static final String CUSTOM_MODEL = "com/simibubi/create/foundation/item/render/CustomRenderedItemModel";
    static final String BSM = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    static final String ITEM_MODEL = "net/minecraft/client/renderer/item/ItemModel";
    static final String RANDOM_SOURCE = "net/minecraft/util/RandomSource";
    static final String RENDER_BSM_DESC = "(L" + BSM + ";I)V";
    static final String RENDER_ITEM_DESC = "(L" + ITEM_MODEL + ";I)V";
    static final String HELPER_NAME = "oalgo$renderLighterOrOriginal";
    static final String HELPER_DESC = "(L" + PARTIAL_RENDERER + ";L" + BSM + ";IL" + CUSTOM_MODEL + ";Z)V";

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
            if ("render".equals(mn.name) && mn.desc.startsWith("(Lnet/minecraft/world/item/ItemStack;L" + CUSTOM_MODEL + ";L" + PARTIAL_RENDERER + ";")) {
                render = mn;
                break;
            }
        }
        if (render == null) {
            throw new IllegalStateException("LighterItemRenderer.render(...) not found");
        }

        // Replace all 6 calls to PartialItemModelRenderer.render(BlockStateModel, int).
        // Call index 3 (4th call) is STANDARD + CLOSED -> forceOriginal = true.
        List<MethodInsnNode> sites = new ArrayList<>();
        for (AbstractInsnNode insn = render.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKEVIRTUAL
                    && PARTIAL_RENDERER.equals(min.owner)
                    && "render".equals(min.name)
                    && RENDER_BSM_DESC.equals(min.desc)) {
                sites.add(min);
            }
        }
        if (sites.size() != 6) {
            throw new IllegalStateException("expected 6 PartialItemModelRenderer.render(BlockStateModel, int) sites, found " + sites.size());
        }

        for (int i = 0; i < sites.size(); i++) {
            MethodInsnNode min = sites.get(i);
            boolean forceOriginal = (i == 3); // STANDARD CLOSED branch
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(ALOAD, 2)); // CustomRenderedItemModel param
            repl.add(new InsnNode(forceOriginal ? ICONST_1 : ICONST_0));
            repl.add(new MethodInsnNode(INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            render.instructions.insertBefore(min, repl);
            render.instructions.remove(min);
        }

        // Emit private static void oalgo$renderLighterOrOriginal(renderer, bsm, light, customModel, forceOriginal)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, HELPER_NAME, HELPER_DESC, null, null);
        Label useOriginal = new Label();
        h.visitCode();
        // if (forceOriginal || bsm == null) goto useOriginal
        h.visitVarInsn(ILOAD, 4);
        h.visitJumpInsn(IFNE, useOriginal);
        h.visitVarInsn(ALOAD, 1);
        h.visitJumpInsn(IFNULL, useOriginal);
        // ArrayList parts = new ArrayList();
        h.visitTypeInsn(NEW, "java/util/ArrayList");
        h.visitInsn(DUP);
        h.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        h.visitVarInsn(ASTORE, 5);
        // bsm.collectParts(RandomSource.create(), parts);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKESTATIC, RANDOM_SOURCE, "create", "()L" + RANDOM_SOURCE + ";", true);
        h.visitVarInsn(ALOAD, 5);
        h.visitMethodInsn(INVOKEINTERFACE, BSM, "collectParts", "(L" + RANDOM_SOURCE + ";Ljava/util/List;)V", true);
        // if (parts.isEmpty()) goto useOriginal
        h.visitVarInsn(ALOAD, 5);
        h.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false);
        h.visitJumpInsn(IFNE, useOriginal);
        // renderer.render(bsm, light); return;
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        h.visitVarInsn(ILOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, PARTIAL_RENDERER, "render", RENDER_BSM_DESC, false);
        h.visitInsn(RETURN);
        // useOriginal: renderer.render(customModel.getOriginalModel(), light); return;
        h.visitLabel(useOriginal);
        h.visitFrame(F_FULL, 5, new Object[]{PARTIAL_RENDERER, BSM, INTEGER, CUSTOM_MODEL, INTEGER}, 0, new Object[]{});
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 3);
        h.visitMethodInsn(INVOKEVIRTUAL, CUSTOM_MODEL, "getOriginalModel", "()L" + ITEM_MODEL + ";", false);
        h.visitVarInsn(ILOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, PARTIAL_RENDERER, "render", RENDER_ITEM_DESC, false);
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
    src = tmp / "PatchP3qCdgLighter.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)


def run_asm(tmp: Path, asm_cp: str, raw: bytes) -> tuple[bytes, bool]:
    cls_file = tmp / "LighterItemRenderer.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3qCdgLighter", str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed:\n{res.stdout}\n{res.stderr}")
    changed = res.stdout.strip() == "1"
    return (cls_file.read_bytes() if changed else raw), changed


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3q_tmp")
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
        if p.is_file() and p.name == CREATE_SUITE_JAR:
            found.append(p)
        elif p.is_dir():
            cand = p / CREATE_SUITE_JAR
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
        print(f"[p3q] no {CREATE_SUITE_JAR} found", file=sys.stderr)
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
            print(f"[p3q] {jar_path.name} LighterItemRenderer originalModel fallback: {status}")
            pending |= changed

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
