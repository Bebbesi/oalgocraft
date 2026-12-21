#!/usr/bin/env python3
"""p3f fix for AE2-Suite-26.4.jar (every resource reload fails: "Cannot register an item twice.").

Root cause (found in client log 2026-12-20-1, 03:46:56 / 03:47:08 / 03:48:52):
  The 26.4 port of ExtendedAE moved `ClientRegistryHandler.registerModels` from
  the one-shot `RegisterBlockStateModels` to `RegisterBlockModelsEvent`, which
  MC 26.4 fires on EVERY resource reload (ModelManager.reload ->
  BuiltInBlockModels.createBlockModels). The handler calls the static AE2 API
  `StorageCellModels.registerModel(...)`, which throws
  `IllegalArgumentException("Cannot register an item twice.")` the 2nd time.
  So any reload after startup (resource pack change, F3+T, language/mipmap
  change) fails -> "Caught error loading resourcepacks, removing all selected
  resourcepacks" -> the fallback reload fails the same way.
  Atlases are already re-uploaded at that point (TextureAtlas.upload ->
  clearTextureData closes the old sprites' NativeImages) but ModelManager never
  applies, so live block models keep pointing at closed sprites:
  Distant Horizons then logs thousands of "Image is not allocated." and renders
  leaves/water/kelp LODs hot pink; chunk UVs point into a re-stitched atlas.
  The 3rd failed reload (in-world) was followed 2 s later by VK_ERROR_DEVICE_LOST.

Fix (idempotent, 1 class, OW2 ASM 9.x):
  Make `appeng.api.client.StorageCellModels.registerModel(ItemLike, Identifier)`
  idempotent: if the item is already registered, return (first wins) instead of
  throwing. AE2/AppFlux/MEGA register once (InitializeClientRegistriesEvent);
  only ExtendedAE re-registers per reload, with identical values.

Usage:
  python -B port/tools/patch_swarm_p3f_ae2_cellmodel_reload_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3f_ae2_cellmodel_reload_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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
import zlib
from pathlib import Path

TARGET_JAR = "AE2-Suite-26.4.jar"
TARGET_CLASS = "appeng/api/client/StorageCellModels.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAe2CellModels {
    static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String METHOD_NAME = "registerModel";
    static final String METHOD_DESC = "(L" + ITEM_LIKE + ";L" + IDENT + ";)V";
    static final String IMPL_NAME = "oalgo$registerModelImpl";

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("Expected <classFile>");
        }
        Path p = Path.of(args[0]);
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean hasImpl = false;
        boolean hasRegistry = false;
        MethodNode target = null;
        for (FieldNode f : cn.fields) {
            if ("registry".equals(f.name) && "Ljava/util/Map;".equals(f.desc)) {
                hasRegistry = true;
            }
        }
        for (MethodNode m : cn.methods) {
            if (IMPL_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) {
                hasImpl = true;
            }
            if (METHOD_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) {
                target = m;
            }
        }
        if (target == null || !hasRegistry) {
            throw new IllegalStateException("Missing " + cn.name + "." + METHOD_NAME + METHOD_DESC + " or field registry");
        }
        if (hasImpl) {
            System.out.println("0");
            return;
        }

        // Rename original (keeps its frames and null checks), add a guarded wrapper.
        target.name = IMPL_NAME;
        target.access = (target.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED))
                | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrapper = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, METHOD_NAME, METHOD_DESC, null, null);
        InsnList il = wrapper.instructions;
        LabelNode lCall = new LabelNode();
        // if (itemLike != null && registry.containsKey(itemLike.asItem())) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCall));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "registry", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_LIKE, "asItem", "()Lnet/minecraft/world/item/Item;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {ITEM_LIKE, IDENT}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IMPL_NAME, METHOD_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrapper);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println("1");
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    key = prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
    needed = ("core", "tree", "util", "analysis")
    missing = [k for k in needed if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in needed)


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / "PatchAe2CellModels.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == TARGET_JAR:
            out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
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


def process_jar(jar_path: Path, cp: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            raise RuntimeError(f"{TARGET_CLASS} not found in {jar_path}")
        raw = z.read(TARGET_CLASS)

    cls_file = tmp / "StorageCellModels.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", cp, "PatchAe2CellModels", str(cls_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    changed = int(res.stdout.strip())
    if changed == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path}")
        return 1

    new_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_ae2_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes if info.filename == TARGET_CLASS else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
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
        print(f"PATCHED: {jar_path} (StorageCellModels.class, {len(raw)} -> {len(new_bytes)} B)")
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
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_ae2_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
