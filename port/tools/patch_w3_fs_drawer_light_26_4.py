#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Titanium-Suite-26.4.jar (MC 26.4).

Fixes pitch-black Functional Storage drawer item icons, upgrade icons, fluid quads,
fill indicators, and dark count text:

Both `BaseDrawerRenderer.extractRenderState` (superclass of `DrawerRenderer`,
`CompactingDrawerRenderer`, `SimpleCompactingDrawerRenderer`, and `EnderDrawerRenderer`)
and `FluidDrawerRenderer.extractRenderState` only call
`BlockEntityRenderState.extractBase(tile, state, overlay)`. Because drawer blocks are
full opaque cubes, `extractBase` computes `state.lightCoords` via
`LightCoordsUtil.getLightCoords(tile.getLevel(), tile.getBlockPos())`, which returns `0`
(sky=0, block=0) inside the drawer block. All five drawer renderers then pass
`state.lightCoords` to item models, text (`submitText`), indicator quads, and fluid quads.

Fix:
- Immediately after `BlockEntityRenderState.extractBase(tile, state, overlay)` and
  `state.tile = tile;` in both `BaseDrawerRenderer.extractRenderState` and
  `FluidDrawerRenderer.extractRenderState`, sample light from the adjacent block in
  front of the drawer face:
      Level level = tile.getLevel();
      if (level != null) {
          Direction facing = tile.getFacingDirection();
          if (facing != null) {
              state.lightCoords = LightCoordsUtil.getLightCoords(
                  level, tile.getBlockPos().relative(facing));
          }
      }
  (Note: MC 26.4 replaced `LevelRenderer.getLightColor` with
  `net.minecraft.util.LightCoordsUtil.getLightCoords(BlockAndLightGetter, BlockPos)`,
  matching `BlockEntityRenderState.extractBase` itself.)
- Guarding `level != null` before `tile.getFacingDirection()` prevents NPE because
  `ControllableDrawerTile.getFacingDirection()` reads `this.level` directly.
- Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit
  `F_NEW` frame, zero `COMPUTE_FRAMES`), verified with `CheckClassAdapter` and
  `BasicVerifier`.

Usage:
  python -B port/tools/patch_w3_fs_drawer_light_26_4.py --check <jar_or_mods_dir>
  python -B port/tools/patch_w3_fs_drawer_light_26_4.py --apply <jar_or_mods_dir>
  python -B port/tools/patch_w3_fs_drawer_light_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "Titanium-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = [
    "com/buuz135/functionalstorage/client/BaseDrawerRenderer.class",
    "com/buuz135/functionalstorage/client/FluidDrawerRenderer.class",
]

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchFsDrawerLight {
    private static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BE_STATE =
            "net/minecraft/client/renderer/blockentity/state/BlockEntityRenderState";
    private static final String CONTROLLABLE_TILE =
            "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String LIGHT_COORDS_UTIL = "net/minecraft/util/LightCoordsUtil";
    private static final String LIGHT_COORDS_DESC =
            "(Lnet/minecraft/world/level/BlockAndLightGetter;Lnet/minecraft/core/BlockPos;)I";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String CRUMBLING =
            "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay";
    private static final String EXTRACT_BASE_DESC =
            "(Lnet/minecraft/world/level/block/entity/BlockEntity;"
                    + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
                    + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V";

    private record Target(String rendererClass, String tileClass, String stateClass, String methodDesc) {}

    private static final List<Target> TARGETS = List.of(
            new Target(
                    "com/buuz135/functionalstorage/client/BaseDrawerRenderer",
                    CONTROLLABLE_TILE,
                    "com/buuz135/functionalstorage/client/BaseDrawerRenderer$DrawerRenderState",
                    "(Lcom/buuz135/functionalstorage/block/tile/ControllableDrawerTile;"
                            + "Lcom/buuz135/functionalstorage/client/BaseDrawerRenderer$DrawerRenderState;"
                            + "FLnet/minecraft/world/phys/Vec3;"
                            + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V"),
            new Target(
                    "com/buuz135/functionalstorage/client/FluidDrawerRenderer",
                    "com/buuz135/functionalstorage/block/tile/FluidDrawerTile",
                    "com/buuz135/functionalstorage/client/FluidDrawerRenderer$FluidDrawerRenderState",
                    "(Lcom/buuz135/functionalstorage/block/tile/FluidDrawerTile;"
                            + "Lcom/buuz135/functionalstorage/client/FluidDrawerRenderer$FluidDrawerRenderState;"
                            + "FLnet/minecraft/world/phys/Vec3;"
                            + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V")
    );

    private static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                        "BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean isCall(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == opcode
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    private static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == opcode
                && f.owner.equals(owner)
                && f.name.equals(name)
                && f.desc.equals(desc);
    }

    private static boolean isAlreadyPatched(MethodNode mn) {
        int getLevel = 0;
        int getFacing = 0;
        int getPos = 0;
        int relative = 0;
        int getLight = 0;
        int putLight = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, BE, "getLevel", "()L" + LEVEL + ";")) {
                getLevel++;
            } else if (isCall(n, Opcodes.INVOKEVIRTUAL, CONTROLLABLE_TILE, "getFacingDirection", "()L" + DIRECTION + ";")) {
                getFacing++;
            } else if (isCall(n, Opcodes.INVOKEVIRTUAL, BE, "getBlockPos", "()L" + BLOCK_POS + ";")) {
                getPos++;
            } else if (isCall(n, Opcodes.INVOKEVIRTUAL, BLOCK_POS, "relative", "(L" + DIRECTION + ";)L" + BLOCK_POS + ";")) {
                relative++;
            } else if (isCall(n, Opcodes.INVOKESTATIC, LIGHT_COORDS_UTIL, "getLightCoords", LIGHT_COORDS_DESC)) {
                getLight++;
            } else if (isField(n, Opcodes.PUTFIELD, BE_STATE, "lightCoords", "I")) {
                putLight++;
            }
        }
        return getLevel == 1 && getFacing == 1 && getPos == 1 && relative == 1 && getLight == 1 && putLight == 1;
    }

    private static AbstractInsnNode findOriginalReturn(MethodNode mn, Target t) {
        boolean sawExtractBase = false;
        boolean sawPutTile = false;
        int returns = 0;
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, BE_STATE, "extractBase", EXTRACT_BASE_DESC)) {
                sawExtractBase = true;
            } else if (isField(n, Opcodes.PUTFIELD, t.stateClass, "tile", "L" + t.tileClass + ";")) {
                sawPutTile = true;
            } else if (n.getOpcode() == Opcodes.RETURN) {
                returns++;
                ret = n;
            }
        }
        if (!sawExtractBase || !sawPutTile || returns != 1 || ret == null) {
            throw new IllegalStateException(
                    "Unexpected extractRenderState shape in " + t.rendererClass
                            + " (extractBase=" + sawExtractBase
                            + " putTile=" + sawPutTile
                            + " returns=" + returns + ")");
        }
        return ret;
    }

    private static void patchMethod(MethodNode mn, Target t) {
        AbstractInsnNode ret = findOriginalReturn(mn, t);
        LabelNode lEnd = new LabelNode();
        Object[] frameLocals = new Object[] {
                t.rendererClass,
                t.tileClass,
                t.stateClass,
                Opcodes.FLOAT,
                VEC3,
                CRUMBLING
        };

        InsnList insns = new InsnList();
        // Level level = tile.getLevel();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getLevel", "()L" + LEVEL + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));
        // if (level == null) goto lEnd;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        // Direction facing = tile.getFacingDirection();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, CONTROLLABLE_TILE, "getFacingDirection", "()L" + DIRECTION + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // if (facing == null) goto lEnd;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        // state.lightCoords = LightCoordsUtil.getLightCoords(level, tile.getBlockPos().relative(facing));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getBlockPos", "()L" + BLOCK_POS + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, BLOCK_POS, "relative", "(L" + DIRECTION + ";)L" + BLOCK_POS + ";", false));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, LIGHT_COORDS_UTIL, "getLightCoords", LIGHT_COORDS_DESC, false));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, BE_STATE, "lightCoords", "I"));
        // lEnd:
        insns.add(lEnd);
        insns.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 0, new Object[0]));

        mn.instructions.insertBefore(ret, insns);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        int already = 0;
        int applied = 0;

        for (Target t : TARGETS) {
            String rel = t.rendererClass + ".class";
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing target class: " + rel);
            }
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            MethodNode mn = null;
            for (MethodNode cand : cn.methods) {
                if (cand.name.equals("extractRenderState") && cand.desc.equals(t.methodDesc)) {
                    mn = cand;
                    break;
                }
            }
            if (mn == null) {
                throw new IllegalStateException("Missing extractRenderState" + t.methodDesc + " in " + rel);
            }

            if (isAlreadyPatched(mn)) {
                already++;
                if ("apply".equals(mode)) {
                    Path op = outDir.resolve(rel);
                    Files.createDirectories(op.getParent());
                    Files.write(op, raw);
                }
                continue;
            }

            pending++;
            if ("check".equals(mode)) {
                System.out.println("PENDING: " + rel);
                continue;
            }

            patchMethod(mn, t);
            if (!isAlreadyPatched(mn)) {
                throw new IllegalStateException("Post-patch verification failed in " + rel);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, cn.name);
            Path op = outDir.resolve(rel);
            Files.createDirectories(op.getParent());
            Files.write(op, out);
            applied++;
        }

        if ("check".equals(mode)) {
            System.out.println("CHECK_PENDING=" + pending + " ALREADY=" + already);
            System.exit(pending == 0 ? 0 : 1);
        } else {
            System.out.println("APPLIED=" + applied + " ALREADY=" + already);
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        cand = target / JAR_NAME
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{JAR_NAME} not found in directory {target}")
    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")
    return target


def _compile_patcher(work: Path) -> str:
    asm_jars = find_asm_paths()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work / "PatchFsDrawerLight.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", cp, "-d", str(work), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{work}{os.pathsep}{cp}"


def _extract_targets(jar: Path, dst: Path) -> None:
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Jar {jar.name} missing required entry {rel}")
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(rel))


def _check_jar(jar: Path) -> int:
    try:
        jar = resolve_jar(jar)
        with zipfile.ZipFile(jar, "r") as zf:
            names = set(zf.namelist())
            if not all(rel in names for rel in TARGET_CLASSES):
                missing = [rel for rel in TARGET_CLASSES if rel not in names]
                print(f"[ERROR] {jar} missing Functional Storage drawer renderers: {missing}", file=sys.stderr)
                return 2
    except (OSError, zipfile.BadZipFile) as exc:
        print(f"[ERROR] Invalid jar {jar}: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="fs_light_chk_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        try:
            _extract_targets(jar, in_dir)
            cp = _compile_patcher(work)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        java = find_java_tool("java")
        proc = subprocess.run(
            [java, "-cp", cp, "PatchFsDrawerLight", "check", str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            print(proc.stderr.strip(), file=sys.stderr)
        return proc.returncode


def _apply_jar(jar: Path) -> int:
    try:
        jar = resolve_jar(jar)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    chk = _check_jar(jar)
    if chk == 0:
        print(f"[OK] Already patched: {jar}")
        return 0
    if chk == 2:
        return 2

    with tempfile.TemporaryDirectory(prefix="fs_light_app_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        try:
            _extract_targets(jar, in_dir)
            cp = _compile_patcher(work)
            java = find_java_tool("java")
            proc = subprocess.run(
                [java, "-cp", cp, "PatchFsDrawerLight", "apply", str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.returncode != 0:
                print(proc.stderr.strip(), file=sys.stderr)
                return 2

            replacements = {rel: (out_dir / rel).read_bytes() for rel in TARGET_CLASSES}

            tmp_jar = work / jar.name
            seen: set[str] = set()
            with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    if name in replacements:
                        zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = info.compress_type
                        zout.writestr(zi, replacements[name])
                    else:
                        data = zin.read(name)
                        zi = zipfile.ZipInfo(name, date_time=info.date_time)
                        zi.external_attr = info.external_attr
                        zi.internal_attr = info.internal_attr
                        zi.create_system = info.create_system
                        zi.comment = info.comment
                        zi.extra = info.extra
                        zi.compress_type = info.compress_type
                        zout.writestr(zi, data)

            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar)
            print(f"[PATCHED] {jar} sha256={sha256_file(jar)}")
            return 0
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2


def _self_test(jar: Path) -> int:
    try:
        jar = resolve_jar(jar)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="fs_light_st_") as td:
        work = Path(td)
        bad = work / "not_a_jar.jar"
        bad.write_bytes(b"invalid")
        neg_rc = _check_jar(bad)
        if neg_rc != 2:
            print(f"[FAIL] NEG_RC={neg_rc} (expected 2)", file=sys.stderr)
            return 2

        copy1 = work / "copy1.jar"
        copy2 = work / "copy2.jar"
        shutil.copy2(jar, copy1)
        shutil.copy2(jar, copy2)

        pre_rc = _check_jar(copy1)
        if pre_rc not in (0, 1):
            print(f"[FAIL] pre_rc={pre_rc}", file=sys.stderr)
            return 2

        if _apply_jar(copy1) != 0:
            return 2
        post_rc = _check_jar(copy1)
        sha1 = sha256_file(copy1)
        if _apply_jar(copy1) != 0:
            return 2
        sha1_idem = sha256_file(copy1)

        if _apply_jar(copy2) != 0:
            return 2
        sha2 = sha256_file(copy2)

        with zipfile.ZipFile(copy1, "r") as zf:
            bad_zip = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            majors = {
                rel: int.from_bytes(zf.read(rel)[6:8], "big")
                for rel in TARGET_CLASSES
            }

        idem = sha1 == sha1_idem
        det = sha1 == sha2
        print(
            f"SELFTEST pre={pre_rc} post={post_rc} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} bad_zip={bad_zip} dups={dups} majors={majors} sha={sha1[:16]}"
        )
        if post_rc != 0 or not idem or not det or bad_zip is not None or dups != 0:
            return 2
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Patch Functional Storage drawer front-face lighting in Titanium-Suite-26.4.jar"
    )
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", type=Path, help="Check if jar is patched (0=yes, 1=no, 2=err)")
    grp.add_argument("--apply", type=Path, help="Apply patch atomically to jar")
    grp.add_argument("--self-test", type=Path, help="Run idempotency/determinism/negative self-test on a temp copy")
    args = ap.parse_args()
    if args.check:
        return _check_jar(args.check)
    if args.apply:
        return _apply_jar(args.apply)
    return _self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
