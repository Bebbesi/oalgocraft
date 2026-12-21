#!/usr/bin/env python3
"""p3p: Fix Twilight Forest portal immediate disappearance after creation (MC 26.4).

Root cause (verified live on isolated NF 26.4.0.32-beta + MC 26.4 bytecode):
  In MC 1.21.1, ``Fluids.WATER`` (source) and ``Fluids.FLOWING_WATER`` (flowing) were
  distinct ``Fluid`` instances. ``TFPortalBlock.getFluidState()`` returned flowing water
  (level 1, so Sugar Cane survives around the portal and water stays below the 13px
  portal surface), so a scheduled ``Fluids.WATER`` tick did NOT match
  ``fluidState.is(Fluids.WATER)`` in ``ServerLevel.tickFluid``.
  In MC 26.4, Mojang removed ``Fluids.FLOWING_WATER`` and unified source and flowing
  water into one ``Fluids.WATER`` instance (distinguished only by ``FluidState.isSource()``).
  When ``TFPortalBlock.tryToCreatePortal()`` replaces the 2x2 water pool cell-by-cell
  using ``Block.UPDATE_CLIENTS`` (2, without ``UPDATE_KNOWN_SHAPE`` bit 16):
    1. ``Level.markAndNotifyBlock`` runs ``LiquidBlock.updateShape`` on the still-water
       neighbor cells, scheduling ``Fluids.WATER`` ticks (5 ticks later).
    2. Even if a water bucket was placed <5 ticks earlier, pending ``Fluids.WATER``
       ticks are already queued in ``ServerLevel.fluidTicks``.
    3. 1-5 ticks later, ``ServerLevel.tickFluid(pos, Fluids.WATER)`` matches
       ``TFPortalBlock.getFluidState()`` (``Fluids.WATER.getFlowing(1)``), enters
       ``FlowingFluid.tick()``, sees ``!fluidState.isSource()``, computes
       ``getNewLiquid() == Fluids.EMPTY``, and calls ``setBlockAndUpdate(pos, Blocks.AIR)``.
    4. That triggers ``TFPortalBlock.neighborChanged`` on the adjacent portal blocks,
       turning them back into ``Blocks.WATER`` (which refills the 4th cell via infinite
       water) — causing the portal to appear on lightning strike and vanish within 0.25s.

Two-layer fix (self-contained in ``TwilightForest-Suite-26.4.jar`` / ``twilightforest``):
  1. ``TFPortalBlock.tryToCreatePortal``: pass ``Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE``
     (18) instead of ``Block.UPDATE_CLIENTS`` (2) when placing ``TWILIGHT_PORTAL``, so
     portal formation does not trigger ``LiquidBlock.updateShape`` fluid tick scheduling.
  2. ``twilightforest.mixin.TFPortalFlowingFluidMixin`` (registered via
     ``twilightforest_portal_fix.mixins.json`` in ``META-INF/neoforge.mods.toml``):
     ``@Mixin(FlowingFluid.class)`` ``@Inject(method = "tick(...)", at = @At("HEAD"),
     cancellable = true)`` canceling immediately whenever
     ``blockState.getBlock() instanceof TFPortalBlock``. Preserves
     ``TFPortalBlock.getFluidState() == Fluids.WATER.getFlowing(1)`` (Sugar Cane survives,
     no water z-fighting above 13px portal face) and preserves ``neighborChanged``
     (breaking border grass/dirt still collapses the portal back to water).

Usage:
  python -B patch_swarm_p3p_tf_portal_fluid_tick_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3p_tf_portal_fluid_tick_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

TF_PORTAL_CLS = "twilightforest/block/TFPortalBlock.class"
MIXIN_CLS = "twilightforest/mixin/TFPortalFlowingFluidMixin.class"
MIXIN_JSON = "twilightforest_portal_fix.mixins.json"
MODS_TOML = "META-INF/neoforge.mods.toml"
MANIFEST_PATH = "META-INF/MANIFEST.MF"

MIXIN_JSON_BYTES = (
    json.dumps(
        {
            "required": True,
            "minVersion": "0.8",
            "package": "twilightforest.mixin",
            "compatibilityLevel": "JAVA_21",
            "mixins": ["TFPortalFlowingFluidMixin"],
            "injectors": {"defaultRequire": 1},
        },
        indent=2,
    )
    + "\n"
).encode("utf-8")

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
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchP3pTfPortalFluidTick implements Opcodes {
    static final String PORTAL_OWNER = "twilightforest/block/TFPortalBlock";
    static final String TRY_CREATE_DESC =
        "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;"
        + "Lnet/minecraft/world/entity/item/ItemEntity;Lnet/minecraft/world/entity/player/Player;)Z";
    static final String SET_BLOCK_OWNER = "net/minecraft/server/level/ServerLevel";
    static final String SET_BLOCK_DESC =
        "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z";

    static final String MIXIN_NAME = "twilightforest/mixin/TFPortalFlowingFluidMixin";
    static final String TICK_TARGET =
        "tick(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;"
        + "Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/material/FluidState;)V";
    static final String INJECT_DESC =
        "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;"
        + "Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/material/FluidState;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    public static void main(String[] args) throws Exception {
        Path portalPath = Path.of(args[0]);
        Path mixinOutPath = Path.of(args[1]);
        byte[] origPortal = Files.readAllBytes(portalPath);
        byte[] patchedPortal = patchPortalBlock(origPortal);
        boolean portalChanged = !Arrays.equals(origPortal, patchedPortal);
        if (portalChanged) {
            verifyClass(patchedPortal);
            Files.write(portalPath, patchedPortal);
        }
        byte[] mixinBytes = buildMixinClass();
        verifyClass(mixinBytes);
        Files.write(mixinOutPath, mixinBytes);
        System.out.println(portalChanged ? "1" : "0");
    }

    static void verifyClass(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    static byte[] patchPortalBlock(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("tryToCreatePortal".equals(mn.name) && TRY_CREATE_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("TFPortalBlock.tryToCreatePortal not found");
        }

        int alreadyPatched = 0;
        int patched = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKEVIRTUAL
                    && SET_BLOCK_OWNER.equals(min.owner)
                    && "setBlock".equals(min.name)
                    && SET_BLOCK_DESC.equals(min.desc)) {
                AbstractInsnNode prev = min.getPrevious();
                while (prev != null && (prev instanceof LabelNode || prev instanceof LineNumberNode)) {
                    prev = prev.getPrevious();
                }
                if (prev == null) {
                    throw new IllegalStateException("Missing flag operand before ServerLevel.setBlock");
                }
                if (prev instanceof IntInsnNode iin && iin.getOpcode() == BIPUSH && iin.operand == 18) {
                    alreadyPatched++;
                } else if (prev.getOpcode() == ICONST_2) {
                    target.instructions.set(prev, new IntInsnNode(BIPUSH, 18));
                    patched++;
                } else {
                    throw new IllegalStateException("Unexpected setBlock flag opcode: " + prev.getOpcode());
                }
            }
        }

        if (patched == 0 && alreadyPatched == 1) {
            return raw;
        }
        if (patched != 1) {
            throw new IllegalStateException(
                "Expected exactly 1 setBlock(pos, state, 2) in tryToCreatePortal, patched="
                + patched + " alreadyPatched=" + alreadyPatched);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] buildMixinClass() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(
            V21,
            ACC_PUBLIC | ACC_SUPER | ACC_ABSTRACT,
            MIXIN_NAME,
            null,
            "java/lang/Object",
            null
        );
        cw.visitSource("TFPortalFlowingFluidMixin.java", null);

        // @Mixin(FlowingFluid.class)
        AnnotationVisitor mixinAv = cw.visitAnnotation("Lorg/spongepowered/asm/mixin/Mixin;", false);
        AnnotationVisitor valArr = mixinAv.visitArray("value");
        valArr.visit(null, Type.getType("Lnet/minecraft/world/level/material/FlowingFluid;"));
        valArr.visitEnd();
        mixinAv.visitEnd();

        // Default constructor
        MethodVisitor init = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(ALOAD, 0);
        init.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(RETURN);
        init.visitMaxs(1, 1);
        init.visitEnd();

        // @Inject(method = "tick(...)", at = @At("HEAD"), cancellable = true)
        MethodVisitor mv = cw.visitMethod(
            ACC_PRIVATE,
            "twilightforest$preventPortalFluidEvaporation",
            INJECT_DESC,
            null,
            null
        );
        // @Inject has @Retention(RetentionPolicy.RUNTIME) -> visible = true
        AnnotationVisitor injAv = mv.visitAnnotation("Lorg/spongepowered/asm/mixin/injection/Inject;", true);
        AnnotationVisitor mArr = injAv.visitArray("method");
        mArr.visit(null, TICK_TARGET);
        mArr.visitEnd();
        AnnotationVisitor atArr = injAv.visitArray("at");
        AnnotationVisitor atAv = atArr.visitAnnotation(null, "Lorg/spongepowered/asm/mixin/injection/At;");
        atAv.visit("value", "HEAD");
        atAv.visitEnd();
        atArr.visitEnd();
        injAv.visit("cancellable", Boolean.TRUE);
        injAv.visitEnd();

        mv.visitCode();
        Label done = new Label();
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(
            INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/BlockState",
            "getBlock",
            "()Lnet/minecraft/world/level/block/Block;",
            false
        );
        mv.visitTypeInsn(INSTANCEOF, PORTAL_OWNER);
        mv.visitJumpInsn(IFEQ, done);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(
            INVOKEVIRTUAL,
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
            "cancel",
            "()V",
            false
        );
        mv.visitLabel(done);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitInsn(RETURN);
        mv.visitMaxs(1, 6);
        mv.visitEnd();

        cw.visitEnd();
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
        names = [os.path.basename(j) for j in jars]
        if (
            any("asm-" in n and "tree" not in n and "util" not in n and "analysis" not in n for n in names)
            and any("asm-tree-" in n for n in names)
            and any("asm-util-" in n for n in names)
            and any("asm-analysis-" in n for n in names)
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm + asm-tree + asm-util) not found; pass --asm-dir or set ASM_DIR (searched {dirs})")


def compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchP3pTfPortalFluidTick.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)


def run_asm(tmp: Path, asm_cp: str, raw_portal: bytes) -> tuple[bytes, bool, bytes]:
    portal_file = tmp / "TFPortalBlock.class"
    mixin_file = tmp / "TFPortalFlowingFluidMixin.class"
    portal_file.write_bytes(raw_portal)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3pTfPortalFluidTick", str(portal_file), str(mixin_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed:\n{res.stdout}\n{res.stderr}")
    portal_changed = res.stdout.strip() == "1"
    return (portal_file.read_bytes() if portal_changed else raw_portal), portal_changed, mixin_file.read_bytes()


def strip_manifest_digests(raw: bytes) -> bytes:
    """Strip per-entry signature digest sections from MANIFEST.MF (RFC-822 unfolded)."""
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    # Unfold continuation lines
    unfolded: list[str] = []
    for line in text.split("\n"):
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    # Keep only the main section (before the first blank line separating per-entry digest stanzas)
    main_lines: list[str] = []
    for line in unfolded:
        if line == "":
            break
        if line.lower().startswith(("sha-256-digest", "sha1-digest", "md5-digest", "sha-512-digest")):
            continue
        main_lines.append(line)
    return ("\r\n".join(main_lines) + "\r\n\r\n").encode("utf-8")


def patch_mods_toml(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    parsed = tomllib.loads(text)
    existing = [m.get("config") for m in parsed.get("mixins", []) if isinstance(m, dict)]
    if MIXIN_JSON in existing:
        return raw, False
    # Insert [[mixins]] right after the top-level header (before first [[mods]]) so it stays at root table level.
    snippet = f'[[mixins]]\nconfig = "{MIXIN_JSON}"\n\n'
    idx = text.find("[[mods]]")
    if idx != -1:
        new_text = text[:idx] + snippet + text[idx:]
    else:
        new_text = text.rstrip("\n") + "\n\n" + snippet
    reparsed = tomllib.loads(new_text)
    new_mixins = [m.get("config") for m in reparsed.get("mixins", []) if isinstance(m, dict)]
    if MIXIN_JSON not in new_mixins:
        raise RuntimeError(f"Failed to register {MIXIN_JSON} in {MODS_TOML}")
    return new_text.encode("utf-8"), True


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3p_tf_tmp")
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                elif info.filename == MANIFEST_PATH:
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=ENTRY_TIME)
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
                written.add(info.filename)
            for name in sorted(replacements):
                if name not in written:
                    zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, replacements[name])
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


def is_tf_jar(jar_path: Path, explicit: bool = False) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    if not explicit and "twilightforest" not in jar_path.name.lower():
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            return TF_PORTAL_CLS in zf.namelist()
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rc = p.resolve()
            if rc not in seen and is_tf_jar(p, explicit=True):
                seen.add(rc)
                found.append(p)
        elif p.is_dir():
            for c in sorted(p.glob("*.jar")):
                rc = c.resolve()
                if rc not in seen and is_tf_jar(c, explicit=False):
                    seen.add(rc)
                    found.append(c)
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
        print("[p3p] no TwilightForest jar containing TFPortalBlock.class found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        for jar_path in targets:
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                raw_portal = zf.read(TF_PORTAL_CLS)
                raw_toml = zf.read(MODS_TOML)
                cur_mixin = zf.read(MIXIN_CLS) if MIXIN_CLS in names else None
                cur_json = zf.read(MIXIN_JSON) if MIXIN_JSON in names else None

            patched_portal, portal_changed, mixin_bytes = run_asm(tmp, asm_cp, raw_portal)
            patched_toml, toml_changed = patch_mods_toml(raw_toml)
            mixin_changed = cur_mixin != mixin_bytes
            json_changed = cur_json != MIXIN_JSON_BYTES
            changed = portal_changed or toml_changed or mixin_changed or json_changed

            if changed and args.apply:
                repl = {
                    TF_PORTAL_CLS: patched_portal,
                    MIXIN_CLS: mixin_bytes,
                    MIXIN_JSON: MIXIN_JSON_BYTES,
                    MODS_TOML: patched_toml,
                }
                rewrite_jar(jar_path, repl)

            status = "PATCHED" if (changed and args.apply) else ("PENDING" if changed else "OK")
            print(
                f"[p3p] {jar_path.name} TFPortalBlock fluid-tick fix: {status} "
                f"(portal={int(portal_changed)} mixin={int(mixin_changed)} "
                f"json={int(json_changed)} toml={int(toml_changed)})"
            )
            pending |= changed

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
