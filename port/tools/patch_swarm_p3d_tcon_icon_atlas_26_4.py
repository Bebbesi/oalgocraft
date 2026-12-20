#!/usr/bin/env python3
"""p3d fix for TinkersConstruct & Mantle icon/book sprite atlas lookup (MC 26.4).

Root cause:
  In Minecraft 26.4, `*:item/*` sprites live on `AtlasIds.ITEMS` (`items.png`),
  while `tconstruct:gui/modifiers/*` and `*:block/*` sprites live on
  `AtlasIds.BLOCKS` (`blocks.png`).

  1. `TinkersConstruct-26.4-3.12.1-port.11.jar`
     `slimeknights.tconstruct.library.client.modifiers.ModifierIconManager.renderIcon`:
       Hardcodes `AtlasIds.BLOCKS` and calls `blocksAtlas.getSprite(id)`.
       35 out of 158 entries in `assets/tconstruct/tinkering/modifier_icons.json`
       (including `tconstruct:worldbound` -> `minecraft:item/netherite_scrap`,
       `diamond`, `emerald`, `netherite`, `aqua_affinity`, `bucketing`,
       `overslime`, `reinforced`, `silky`, `smelting`, `soulbound`, `wings`,
       `writable`, `zoom`, etc.) reference `*:item/*` sprites and render as
       the missing-texture checkerboard in JEI / modifier screens.

  2. `Mantle-26.4-1.11-port.5.jar`
     `slimeknights.mantle.client.screen.book.element.SpriteElement.<init>(IIFLIdentifier;)V`:
       Same `AtlasIds.BLOCKS`-only `getSprite(id)` lookup for guidebook sprites.

Fix (idempotent, 2 jars / 2 classes, OW2 ASM 9.x):
  Add `private static synthetic TextureAtlasSprite oalgo$getIconSprite(TextureAtlas, Identifier)`
  checking `blocksAtlas.getTextures().get(id)` first (fast path for
  `gui/modifiers/*` and `*:block/*`), then `AtlasIds.ITEMS.getTextures().get(id)`
  for `*:item/*` sprites, and finally falling back to `blocksAtlas.getSprite(id)`.

  (Matches `Mantle`'s own `ModelHelper.resolveSprite` pattern and `SlotIngredientRenderer`
  which already passes `AtlasIds.ITEMS` sprites to `GuiGraphicsExtractor.blitSprite`.)

Usage:
  python -B port/tools/patch_swarm_p3d_tcon_icon_atlas_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3d_tcon_icon_atlas_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar"
MANTLE_JAR = "Mantle-26.4-1.11-port.5.jar"
JAR_TARGETS = {
    TCON_JAR: (
        "modifier_icon",
        "slimeknights/tconstruct/library/client/modifiers/ModifierIconManager.class",
    ),
    MANTLE_JAR: (
        "sprite_element",
        "slimeknights/mantle/client/screen/book/element/SpriteElement.class",
    ),
}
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

public final class PatchTconIconAtlas {
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String ATLAS_MGR = "net/minecraft/client/resources/model/sprite/AtlasManager";
    static final String ATLAS_IDS = "net/minecraft/data/AtlasIds";
    static final String TEX_ATLAS = "net/minecraft/client/renderer/texture/TextureAtlas";
    static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String MAP = "java/util/Map";
    static final String HELPER = "oalgo$getIconSprite";
    static final String HELPER_DESC = "(L" + TEX_ATLAS + ";L" + IDENTIFIER + ";)L" + SPRITE + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Expected <op> <classFile>");
        }
        String op = args[0];
        Path p = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String targetName;
        String targetDesc;
        int expectedSites;
        if ("modifier_icon".equals(op)) {
            targetName = "renderIcon";
            targetDesc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lslimeknights/tconstruct/library/modifiers/Modifier;IIII)V";
            expectedSites = 3;
        } else if ("sprite_element".equals(op)) {
            targetName = "<init>";
            targetDesc = "(IIFLnet/minecraft/resources/Identifier;)V";
            expectedSites = 1;
        } else {
            throw new IllegalArgumentException("Unknown op: " + op);
        }

        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (HELPER.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
            }
        }
        MethodNode mn = requireMethod(cn, targetName, targetDesc);

        int helperCalls = 0;
        int oldCalls = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (cn.name.equals(mi.owner) && HELPER.equals(mi.name) && HELPER_DESC.equals(mi.desc)) {
                    helperCalls++;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && TEX_ATLAS.equals(mi.owner)
                        && "getSprite".equals(mi.name)
                        && ("(L" + IDENTIFIER + ";)L" + SPRITE + ";").equals(mi.desc)) {
                    oldCalls++;
                }
            }
        }

        if (hasHelper && oldCalls == 0 && helperCalls == expectedSites) {
            System.out.println("0");
            return;
        }
        if (hasHelper || oldCalls != expectedSites) {
            throw new IllegalStateException(
                    "Unexpected state in " + cn.name + "." + targetName + ": hasHelper=" + hasHelper
                            + " oldCalls=" + oldCalls + " helperCalls=" + helperCalls);
        }

        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && TEX_ATLAS.equals(mi.owner)
                    && "getSprite".equals(mi.name)
                    && ("(L" + IDENTIFIER + ";)L" + SPRITE + ";").equals(mi.desc)) {
                mn.instructions.set(
                        n,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER, HELPER_DESC, false));
                replaced++;
            }
            n = next;
        }
        if (replaced != expectedSites) {
            throw new IllegalStateException("Expected " + expectedSites + " replacements, got " + replaced);
        }

        cn.methods.add(buildHelper());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println(replaced);
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode buildHelper() {
        // private static synthetic TextureAtlasSprite oalgo$getIconSprite(TextureAtlas blocksAtlas, Identifier id) {
        //     if (id != null) {
        //         TextureAtlasSprite s = blocksAtlas.getTextures().get(id);
        //         if (s != null) return s;
        //         s = Minecraft.getInstance().getAtlasManager().getAtlasOrThrow(AtlasIds.ITEMS).getTextures().get(id);
        //         if (s != null) return s;
        //     }
        //     return blocksAtlas.getSprite(id);
        // }
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER, HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));

        // Check blocksAtlas.getTextures().get(id)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEX_ATLAS, "getTextures", "()L" + MAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPRITE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        LabelNode lCheckItems = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckItems));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckItems);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {TEX_ATLAS, IDENTIFIER, SPRITE}, 0, new Object[0]));

        // Check AtlasIds.ITEMS.getTextures().get(id)
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "getAtlasManager", "()L" + ATLAS_MGR + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ATLAS_IDS, "ITEMS", "L" + IDENTIFIER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATLAS_MGR, "getAtlasOrThrow", "(L" + IDENTIFIER + ";)L" + TEX_ATLAS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEX_ATLAS, "getTextures", "()L" + MAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPRITE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {TEX_ATLAS, IDENTIFIER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TEX_ATLAS, "getSprite", "(L" + IDENTIFIER + ";)L" + SPRITE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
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
    src = tmp / "PatchTconIconAtlas.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in JAR_TARGETS:
            out.append(p)
        elif p.is_dir():
            for name in JAR_TARGETS:
                cand = p / name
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
    op, target_entry = JAR_TARGETS[jar_path.name]
    with zipfile.ZipFile(jar_path, "r") as z:
        if target_entry not in z.namelist():
            raise RuntimeError(f"{target_entry} not found in {jar_path}")
        raw = z.read(target_entry)

    cls_file = tmp / f"{op}.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", cp, "PatchTconIconAtlas", op, str(cls_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    changed = int(res.stdout.strip())
    if changed == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({changed} sites)")
        return 1

    new_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3d_tc_", suffix=".jar", dir=str(jar_path.parent))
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
                data = new_bytes if info.filename == target_entry else zin.read(info.filename)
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
        print(f"PATCHED: {jar_path} ({target_entry}, {changed} sites, {len(raw)} -> {len(new_bytes)} B)")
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
        print(f"ERROR: No target jars ({list(JAR_TARGETS)}) found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3d_tcon_") as td:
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
