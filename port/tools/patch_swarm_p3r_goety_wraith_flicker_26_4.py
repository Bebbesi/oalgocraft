#!/usr/bin/env python3
"""p3r: Fix Goety Wraith (and GoetyEyesLayer mobs) coplanar Z-fighting / flickering in MC 26.4.

Root cause (verified via javap on goety-3.2.3.jar):
  - ``AbstractWraithRenderer.getRenderType`` renders the base Wraith with
    ``RenderTypes.entityTranslucent(texture)``.
  - ``WraithGlowLayer``, ``BorderWraithRenderer$GlowLayer``, and
    ``MuckWraithRenderer$GlowLayer`` all extend ``GoetyEyesLayer`` and render
    ``ModRenderType.wraith(glow)`` -> ``RenderTypes.eyes(glow)`` on the EXACT same
    ``ModModelLayer.WRAITH`` geometry at scale ``1.0f`` (zero dilation/inflation).
  - ``WraithBandsLayer`` and ``WraithSecretLayer`` render ``coloredCutoutModelCopyLayerRender``
    on the EXACT same geometry at scale ``1.0f``.
  Under MC 26.4's Vulkan Reverse-Z / OIT pipeline, coplanar overlay layers at identical
  depth ``z`` produce severe Z-fighting stipple/flickering across the entity.

Fix (pure OW2 ASM 9.x, zero StackMapTable edits, COMPUTE_MAXS):
  Wraps each overlay draw call in a tiny center-anchored ``PoseStack`` push/translate/scale/
  translate/pop around ``(0.0f, 0.9f, 0.0f)`` (so every face offsets ~0.002 blocks outward
  along X/Y/Z with zero visible floating):
    1. ``GoetyEyesLayer.render(...)`` -> ``1.004f`` (fixes all Wraith variants + all GoetyEyesLayer mobs).
    2. ``WraithBandsLayer.render(...)`` -> ``1.006f`` (distinct from glow so bands & glow never fight).
    3. ``WraithSecretLayer.render(...)`` -> ``1.008f`` (distinct from both glow and bands).

Usage:
  python -B patch_swarm_p3r_goety_wraith_flicker_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3r_goety_wraith_flicker_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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

TARGET_JAR = "goety-3.2.3.jar"
EYES_CLS = "com/Polarice3/Goety/client/render/layer/GoetyEyesLayer.class"
BANDS_CLS = "com/Polarice3/Goety/client/render/layer/WraithBandsLayer.class"
SECRET_CLS = "com/Polarice3/Goety/client/render/layer/WraithSecretLayer.class"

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

public final class PatchP3rGoetyWraith implements Opcodes {
    static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    static final String ENTITY_MODEL = "net/minecraft/client/model/EntityModel";
    static final String GOETY_RENDER_LAYER = "com/Polarice3/Goety/client/render/layer/GoetyRenderLayer";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path p = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(p);
        byte[] patched = switch (mode) {
            case "eyes" -> patchEyes(orig, 1.004f);
            case "bands" -> patchWraithLayer(orig, 1.006f);
            case "secret" -> patchWraithLayer(orig, 1.008f);
            default -> throw new IllegalArgumentException("unknown mode: " + mode);
        };
        boolean changed = !Arrays.equals(orig, patched);
        if (changed) {
            Files.write(p, patched);
        }
        System.out.println(changed ? "1" : "0");
    }

    static boolean alreadyPatched(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && POSE.equals(min.owner)
                    && "scale".equals(min.name)
                    && "(FFF)V".equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    static InsnList makePushScale(float scale) {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "pushPose", "()V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(FCONST_0));
        il.add(new LdcInsnNode(0.9f));
        il.add(new InsnNode(FCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "translate", "(FFF)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new LdcInsnNode(scale));
        il.add(new LdcInsnNode(scale));
        il.add(new LdcInsnNode(scale));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "scale", "(FFF)V", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(FCONST_0));
        il.add(new LdcInsnNode(-0.9f));
        il.add(new InsnNode(FCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "translate", "(FFF)V", false));
        return il;
    }

    static InsnList makePop() {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "popPose", "()V", false));
        return il;
    }

    static byte[] patchEyes(byte[] raw, float scale) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode render = null;
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name) && mn.desc.contains("Lnet/minecraft/world/entity/Entity;FFFFFF)V")) {
                render = mn;
                break;
            }
        }
        if (render == null) {
            throw new IllegalStateException("GoetyEyesLayer.render(...) not found");
        }
        if (alreadyPatched(render)) {
            return raw;
        }

        MethodInsnNode call = null;
        for (AbstractInsnNode insn = render.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && ENTITY_MODEL.equals(min.owner)
                    && "renderToBuffer".equals(min.name)) {
                call = min;
                break;
            }
        }
        if (call == null) {
            throw new IllegalStateException("EntityModel.renderToBuffer not found in GoetyEyesLayer.render");
        }

        // Push before the first instruction of render() (single straight-line body).
        AbstractInsnNode first = render.instructions.getFirst();
        while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode)) {
            first = first.getNext();
        }
        render.instructions.insertBefore(first, makePushScale(scale));
        render.instructions.insert(call, makePop());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] patchWraithLayer(byte[] raw, float scale) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode render = null;
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name) && mn.desc.contains("AbstractWraith;FFFFFF)V")) {
                render = mn;
                break;
            }
        }
        if (render == null) {
            throw new IllegalStateException("Wraith layer render(AbstractWraith) not found in " + cn.name);
        }
        if (alreadyPatched(render)) {
            return raw;
        }

        MethodInsnNode call = null;
        for (AbstractInsnNode insn = render.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKESTATIC
                    && "coloredCutoutModelCopyLayerRender".equals(min.name)) {
                call = min;
                break;
            }
        }
        if (call == null) {
            throw new IllegalStateException("coloredCutoutModelCopyLayerRender not found in " + cn.name);
        }

        // Walk back to `aload 0` loading `this` for `getParentModel()`
        AbstractInsnNode start = call;
        while (start != null) {
            if (start instanceof VarInsnNode vin && vin.getOpcode() == ALOAD && vin.var == 0) {
                break;
            }
            start = start.getPrevious();
        }
        if (start == null) {
            throw new IllegalStateException("start of coloredCutoutModelCopyLayerRender args not found in " + cn.name);
        }

        render.instructions.insertBefore(start, makePushScale(scale));
        render.instructions.insert(call, makePop());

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
    src = tmp / "PatchP3rGoetyWraith.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)


def run_asm(tmp: Path, asm_cp: str, mode: str, raw: bytes) -> tuple[bytes, bool]:
    cls_file = tmp / f"{mode}.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3rGoetyWraith", mode, str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed ({mode}):\n{res.stdout}\n{res.stderr}")
    changed = res.stdout.strip() == "1"
    return (cls_file.read_bytes() if changed else raw), changed


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3r_goety_tmp")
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
        print(f"[p3r-goety] no {TARGET_JAR} found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        for jar_path in targets:
            repls: dict[str, bytes] = {}
            with zipfile.ZipFile(jar_path, "r") as zf:
                for m, cls in (("eyes", EYES_CLS), ("bands", BANDS_CLS), ("secret", SECRET_CLS)):
                    raw = zf.read(cls)
                    patched, changed = run_asm(tmp, asm_cp, m, raw)
                    if changed:
                        repls[cls] = patched
            if repls and args.apply:
                rewrite_jar(jar_path, repls)
            status = "PATCHED" if (repls and args.apply) else ("PENDING" if repls else "OK")
            print(f"[p3r-goety] {jar_path.name} ({len(repls)}/3 overlay layers): {status}")
            pending |= bool(repls)

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
