#!/usr/bin/env python3
"""p3f fix for tacz-neoforge-26.4-1.2.0-hotfix2.jar (all guns/ammo/attachments share one GUI icon).

Root cause:
  MC 26.4 draws GUI items through an item atlas cache:
    GuiGraphicsExtractor.item(...) -> new TrackingItemStackRenderState
      -> ItemModelResolver.updateForTopItem -> appendItemLayers
    GuiRenderState.addItem / GuiRenderer.prepareItemElements
      -> GuiItemAtlas.getOrUpdate -> DynamicAtlasAllocator.getOrAllocate(
             TrackingItemStackRenderState.getModelIdentity(), isAnimated())
  The slot key is the list of objects appended via
  ItemStackRenderState.appendModelIdentityElement(...) (vanilla
  SpecialModelWrapper.update appends itself and the extracted argument).
  TaCZ's port hooks `ItemModelResolverMixin.tacz$appendSpecialItemLayers`
  (@Inject HEAD cancellable into appendItemLayers), sets up a
  TaczSpecialModelRenderer layer and cancels, but never appends any identity
  element. Every TaCZ item (gun, ammo, attachment, gun smith table) therefore
  gets the same key (an empty list): the first TaCZ item drawn in a frame is
  rendered into the atlas slot and every other TaCZ item reuses that slot.
  In-hand rendering does not use the atlas, so it looks correct.

Fix (idempotent, 1 class, OW2 ASM 9.x, straight-line insert, no new frames):
  In `tacz$appendSpecialItemLayers`, right after `renderState.setAnimated()`:
      renderState.appendModelIdentityElement(stack.getItem());
      renderState.appendModelIdentityElement(stack.getComponentsPatch());
  GunId/AmmoId/AttachmentId live in the components patch, so each distinct
  item gets its own atlas slot while identical stacks still share one.

Usage:
  python -B patch_swarm_p3f_tacz_gui_icons_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3f_tacz_gui_icons_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TARGET_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
TARGET_CLASS = "com/tacz/guns/mixin/client/ItemModelResolverMixin.class"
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

public final class PatchTaczGuiIcons {
    static final String STATE = "net/minecraft/client/renderer/item/ItemStackRenderState";
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String METHOD_NAME = "tacz$appendSpecialItemLayers";
    static final String METHOD_DESC = "(L" + STATE + ";L" + STACK + ";Lnet/minecraft/world/item/ItemDisplayContext;"
            + "Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/ItemOwner;I"
            + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
    static final String APPEND = "appendModelIdentityElement";

    static boolean isCall(AbstractInsnNode n, String owner, String name) {
        return n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name);
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("Expected <classFile>");
        }
        Path p = Path.of(args[0]);
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (METHOD_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) {
                target = m;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + METHOD_NAME + METHOD_DESC);
        }
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n : target.instructions) {
            if (isCall(n, STATE, APPEND)) {
                System.out.println("0");
                return;
            }
            if (anchor == null && isCall(n, STATE, "setAnimated")) {
                anchor = n;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing ItemStackRenderState.setAnimated() call in " + METHOD_NAME);
        }

        // Straight-line insert (no branches, no new locals): existing frames stay valid.
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STATE, APPEND, "(Ljava/lang/Object;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getComponentsPatch",
                "()Lnet/minecraft/core/component/DataComponentPatch;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STATE, APPEND, "(Ljava/lang/Object;)V", false));
        target.instructions.insert(anchor, il);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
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
    src = tmp / "PatchTaczGuiIcons.java"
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

    cls_file = tmp / "ItemModelResolverMixin.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", cp, "PatchTaczGuiIcons", str(cls_file)],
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
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_tacz_", suffix=".jar", dir=str(jar_path.parent))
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
        print(f"PATCHED: {jar_path} (ItemModelResolverMixin.class, {len(raw)} -> {len(new_bytes)} B)")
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
        with tempfile.TemporaryDirectory(prefix="p3f_tacz_") as td:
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
