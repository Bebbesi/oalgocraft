#!/usr/bin/env python3
"""p3f: items that exist (tooltip works) but render INVISIBLE in MC 26.4.

Root causes (static evidence, see report):
  1. CodeChickenLib ClassModelLoader$Model.geometry() returns a geometry that bakes
     QuadCollection.EMPTY. The 46 Draconic Evolution item models using
     "loader": "codechickenlib:class" (energy crystals, chaos shards, reactor parts,
     modular tools, draconium chest, mob soul) all have parent minecraft:item/generated
     + layer0 (added by run3), but ResolvedModel.findTopGeometry stops at the first
     non-null geometry, so the EMPTY one wins and the parent's generated quads are
     never used; nothing instantiates the IItemRenderer either.
     Fix: geometry() -> return null, so the item/generated layer0 icon is used.
  2. MC 26.4 item tints are ARGB (vanilla tint sources call ARGB.opaque; CuboidItemModelWrapper
     passes the int straight to QuadInstance.setColor). 1.21.1-era tint sources return
     0xRRGGBB, alpha 0 -> fully transparent layer. Productive Bees' item_tint
     (212 item definitions: hives, expansion boxes, nests, combs, spawn eggs) returns
     TextColor/NBT RGB values. Fix: rename calculate() to oalgo$calculateRaw and add a
     branch-free wrapper that sets alpha to 0xFF only when alpha == 0 (no-op for
     colours that already carry alpha). Applied to every ported tint source whose
     calculate() has no ARGB handling (31 classes, 15 jars).
  3. Alex's Caves ACItemstackRenderer.update builds the 2D sprite stack
     (cave_map_inventory / *_sprite) and copies stack.getComponents() onto it, which
     includes the prototype minecraft:item_model of the real item; appendItemLayers then
     resolves alexscaves:cave_map again -> second update() sees a sprite item, finds no
     3D model -> special renderer submits nothing. Fix: route both applyComponents
     calls through oalgo$applySpriteComponents, which restores the sprite's own
     item_model afterwards.
  4. Data: ars_nouveau:item/portal -> block/empty (fully transparent texture) => give
     the Warp Portal item the warp_portal texture; malum soul_of_a_scythe/anchor have
     particle-only models (no item definition) => item definitions pointing at the
     existing *_gui models; 4 mob buckets (atmospheric tetra, environmental koi/slabfish,
     upgrade_aquatic pike) have particle-only models => parent the default variant.

Usage:
  python -B patch_swarm_p3f_invisible_items_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3f_invisible_items_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date / applied, 1 pending (--check), 2 error.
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
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

TINT = "tint_alpha"
TINT_TARGETS = [
    ("Cucumber-Suite-26.4.jar", "com/blakebr0/cucumber/iface/IColored$ItemBlockColors.class"),
    ("Cucumber-Suite-26.4.jar", "com/blakebr0/cucumber/iface/IColored$ItemColors.class"),
    ("Cucumber-Suite-26.4.jar", "com/blakebr0/extendedcrafting/client/tints/RainbowTintSource.class"),
    ("Mekanism-Suite-26.4.jar", "mekanism/client/model/itemtint/ColorComponent.class"),
    ("Mekanism-Suite-26.4.jar", "mekanism/client/model/itemtint/ColorModulationTint.class"),
    ("Mystical-Suite-26.4.jar", "com/blakebr0/mysticalagriculture/client/tints/AugmentTintSource.class"),
    ("Mystical-Suite-26.4.jar", "com/blakebr0/mysticalagriculture/client/tints/CropTintSource.class"),
    ("Mystical-Suite-26.4.jar", "com/blakebr0/mysticalagriculture/client/tints/InfusionCrystalTintSource.class"),
    ("Mystical-Suite-26.4.jar", "com/blakebr0/mysticalagriculture/client/tints/SoulJarTintSource.class"),
    ("Quark-26.4-4.1-490.jar", "org/violetmoon/quark/content/client/module/BucketsShowInhabitantsModule$Client$TropicalFishBucketTint.class"),
    ("Quark-26.4-4.1-490.jar", "org/violetmoon/quark/content/tools/module/PathfinderMapsModule$Client$QuillTintSource.class"),
    ("Quark-26.4-4.1-490.jar", "org/violetmoon/quark/content/world/module/NewStoneTypesModule$Client$MyaliteColorHandler.class"),
    ("Re-Avaritia-neoforge-26.4-1.4.4-release.jar", "committee/nova/mods/avaritia/api/iface/IColored$ItemBlockColors.class"),
    ("Re-Avaritia-neoforge-26.4-1.4.4-release.jar", "committee/nova/mods/avaritia/api/iface/IColored$ItemColors.class"),
    ("Re-Avaritia-neoforge-26.4-1.4.4-release.jar", "committee/nova/mods/avaritia/client/tint/RainbowTintSource.class"),
    ("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedbackpacks/client/init/BackpackTintSources$Accent.class"),
    ("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedbackpacks/client/init/BackpackTintSources$Main.class"),
    ("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedstorage/client/init/StorageTintSources$Accent.class"),
    ("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedstorage/client/init/StorageTintSources$Main.class"),
    ("Titanium-Suite-26.4.jar", "com/buuz135/industrial/proxy/client/ClientProxy$ImprisonedMobTint.class"),
    ("alexsmobs-2.2.3-neoforge+26.4.jar", "com/github/alexthe666/alexsmobs/client/render/AMStraddleboardTint.class"),
    ("compactmachines-neoforge-7.0.89.jar", "dev/compactmods/machines/client/machine/MachineColors$MachineColorTintSource.class"),
    ("deep_aether-26.4-1.1.5.1.jar", "io/github/razordevs/deep_aether/event/DAClientModBusEvents$FloatyScarfTintSource.class"),
    ("malum-26.4-1.8.2.jar", "com/sammy/malum/registry/client/MalumClientRegistries$6.class"),
    ("malum-26.4-1.8.2.jar", "com/sammy/malum/registry/client/MalumClientRegistries$7.class"),
    ("malum-26.4-1.8.2.jar", "com/sammy/malum/registry/client/MalumClientRegistries$8.class"),
    ("malum-26.4-1.8.2.jar", "com/sammy/malum/registry/client/MalumClientRegistries$9.class"),
    ("modular-routers-26.4.0.1.jar", "me/desht/modularrouters/client/item/ModuleTintSource.class"),
    ("pneumaticcraft-repressurized-8.2.25+mc26.4.jar", "me/desht/pneumaticcraft/client/ColorHandlers$TintableItemTint.class"),
    ("productivebees-26.4-13.13.0.jar", "cy/jdkdigital/productivebees/client/render/item/ClientItemProperties$ProductiveBeesItemTint.class"),
    ("supplementaries-26.1.2-4.0.3-neoforge.jar", "net/mehvahdjukaar/supplementaries/client/renderers/color/TippedSpikesColor.class"),
]


def _bucket(parent: str) -> dict:
    return {"parent": parent}


# jar -> list of (kind, entry, op_or_json)
OPS: dict[str, list[tuple[str, str, object]]] = {}
for _jar, _cls in TINT_TARGETS:
    OPS.setdefault(_jar, []).append(("asm", _cls, TINT))
OPS.setdefault("CodeChickenLib-26.4-4.6.1.1.jar", []).append(
    ("asm", "codechicken/lib/model/ClassModelLoader$Model.class", "ccl_geometry_null"))
OPS.setdefault("alexscaves-2.0.4.jar", []).append(
    ("asm", "com/github/alexmodguy/alexscaves/client/render/item/ACItemstackRenderer.class", "ac_sprite_components"))
OPS.setdefault("ars_nouveau-26.4-5.14.0.jar", []).append(
    ("json", "assets/ars_nouveau/models/item/portal.json",
     {"parent": "minecraft:item/generated", "textures": {"layer0": "ars_nouveau:block/warp_portal"}}))
for _n in ("soul_of_a_scythe", "soul_of_the_anchor"):
    OPS.setdefault("malum-26.4-1.8.2.jar", []).append(
        ("json", f"assets/malum/items/{_n}.json",
         {"model": {"type": "minecraft:model", "model": f"malum:item/{_n}_gui"}}))
OPS.setdefault("atmospheric-26.4-7.1.1.jar", []).append(
    ("json", "assets/atmospheric/models/item/tetra_bucket.json", _bucket("atmospheric:item/tetra_bucket/beacon")))
OPS.setdefault("environmental-26.4-5.1.0.jar", []).extend([
    ("json", "assets/environmental/models/item/koi_bucket.json", _bucket("environmental:item/koi_bucket/kohaku")),
    ("json", "assets/environmental/models/item/slabfish_bucket.json", _bucket("environmental:item/slabfish_bucket/aspen")),
])
OPS.setdefault("upgrade_aquatic-26.4-7.0.4.jar", []).append(
    ("json", "assets/upgrade_aquatic/models/item/pike_bucket.json", _bucket("upgrade_aquatic:item/pike_bucket/amur")))


JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchInvisibleItems {
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String DCMAP = "net/minecraft/core/component/DataComponentMap";
    static final String DCTYPE = "net/minecraft/core/component/DataComponentType";
    static final String TINT_DESC = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/world/entity/LivingEntity;)I";
    static final String RAW = "oalgo$calculateRaw";
    static final String GEOM_DESC = "()Lnet/minecraft/client/resources/model/geometry/UnbakedGeometry;";
    static final String APPLY_DESC = "(L" + DCMAP + ";)V";
    static final String SPRITE_HELPER = "oalgo$applySpriteComponents";
    static final String SPRITE_DESC = "(L" + STACK + ";L" + DCMAP + ";)V";

    // c | (((c >>> 24) - 1) >> 31 & 0xFF000000): alpha 0 -> 0xFF, otherwise unchanged; no branches, no frames.
    static void emitAlphaFix(InsnList il) {
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.IUSHR));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new LdcInsnNode(0xFF000000));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new InsnNode(Opcodes.IOR));
    }

    static MethodNode find(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        return null;
    }

    static int tintAlpha(ClassNode cn) {
        if (find(cn, RAW, TINT_DESC) != null) return 0;
        MethodNode orig = find(cn, "calculate", TINT_DESC);
        if (orig == null || (orig.access & Opcodes.ACC_STATIC) != 0) throw new IllegalStateException("no calculate in " + cn.name);
        orig.name = RAW;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        MethodNode w = new MethodNode(Opcodes.ACC_PUBLIC, "calculate", TINT_DESC, null, null);
        InsnList il = w.instructions;
        for (int i = 0; i < 4; i++) il.add(new VarInsnNode(Opcodes.ALOAD, i));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, RAW, TINT_DESC, false));
        emitAlphaFix(il);
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(w);
        return 1;
    }

    static int cclGeometryNull(ClassNode cn) {
        MethodNode m = find(cn, "geometry", GEOM_DESC);
        if (m == null) throw new IllegalStateException("no geometry() in " + cn.name);
        AbstractInsnNode a = m.instructions.getFirst();
        while (a != null && a.getOpcode() < 0) a = a.getNext();
        if (a != null && a.getOpcode() == Opcodes.ACONST_NULL) return 0;
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    static int acSpriteComponents(ClassNode cn) {
        MethodNode upd = null;
        for (MethodNode m : cn.methods) if (m.name.equals("update")) upd = m;
        if (upd == null) throw new IllegalStateException("no update() in " + cn.name);
        int sites = 0;
        for (AbstractInsnNode n : upd.instructions.toArray()) {  // snapshot: set() unlinks the old node
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(STACK) && mi.name.equals("applyComponents") && mi.desc.equals(APPLY_DESC)) {
                upd.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, SPRITE_HELPER, SPRITE_DESC, false));
                sites++;
            }
        }
        if (find(cn, SPRITE_HELPER, SPRITE_DESC) == null) {
            if (sites != 2) throw new IllegalStateException("expected 2 applyComponents sites, got " + sites);
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, SPRITE_HELPER, SPRITE_DESC, null, null);
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "applyComponents", APPLY_DESC, false));
            // copied map carries the real item's prototype item_model; give the sprite its own back
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "ITEM_MODEL", "L" + DCTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getPrototype", "()L" + DCMAP + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "ITEM_MODEL", "L" + DCTYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DCMAP, "get", "(L" + DCTYPE + ";)Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "set", "(L" + DCTYPE + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            return 1;
        }
        if (sites != 0) throw new IllegalStateException("helper present but " + sites + " unpatched sites");
        return 0;
    }

    // Self-check: run emitAlphaFix in a throwaway class and assert results.
    static void selfTest() throws Exception {
        ClassNode t = new ClassNode();
        t.version = Opcodes.V17; t.access = Opcodes.ACC_PUBLIC; t.name = "OalgoAlphaT"; t.superName = "java/lang/Object";
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "f", "(I)I", null, null);
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        emitAlphaFix(m.instructions);
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        t.methods.add(m);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        t.accept(cw);
        byte[] b = cw.toByteArray();
        Class<?> c = new ClassLoader() { Class<?> d() { return defineClass("OalgoAlphaT", b, 0, b.length); } }.d();
        java.lang.reflect.Method f = c.getMethod("f", int.class);
        int[][] cases = {{0x123456, 0xFF123456}, {0, 0xFF000000}, {-1, -1}, {0x01000000, 0x01000000}, {0x80ABCDEF, 0x80ABCDEF}, {0x00FFFFFF, -1}};
        for (int[] cs : cases) {
            int r = (Integer) f.invoke(null, cs[0]);
            if (r != cs[1]) throw new AssertionError(Integer.toHexString(cs[0]) + " -> " + Integer.toHexString(r));
        }
    }

    public static void main(String[] args) throws Exception {
        selfTest();
        String op = args[0];
        Path p = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        int changed = switch (op) {
            case "tint_alpha" -> tintAlpha(cn);
            case "ccl_geometry_null" -> cclGeometryNull(cn);
            case "ac_sprite_components" -> acSpriteComponents(cn);
            default -> throw new IllegalArgumentException(op);
        };
        if (changed != 0) {
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Files.write(p, out);
        }
        System.out.println(changed);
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
                part = name.split("-", 2)
                if len(part) >= 2:
                    key = part[1] if part[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / "PatchInvisibleItems.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-nowarn", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in OPS:
            out.append(p)
        elif p.is_dir():
            out.extend(p / n for n in sorted(OPS) if (p / n).is_file())
    return out


def json_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar, "r") as z:
        names = set(z.namelist())
        for i, (kind, entry, op) in enumerate(OPS[jar.name]):
            if kind == "asm":
                if entry not in names:
                    raise RuntimeError(f"{entry} not found in {jar}")
                f = tmp / f"c{i}.class"
                f.write_bytes(z.read(entry))
                res = subprocess.run(["java", "-cp", cp, "PatchInvisibleItems", str(op), str(f)],
                                     capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"{jar.name}:{entry}: {res.stderr.strip()}")
                if res.stdout.strip() != "0":
                    replacements[entry] = f.read_bytes()
            else:
                want = json_bytes(op)
                if entry not in names or z.read(entry) != want:
                    replacements[entry] = want
    if not replacements:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({len(replacements)} entries)")
        return 1

    fd, name = tempfile.mkstemp(prefix=".p3f_inv_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    out = Path(name)
    try:
        expected: list[tuple[str, int, int]] = []
        pending = dict(replacements)
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(out, "w") as zout:
            seen: set[str] = set()

            def put(fname: str, data: bytes, date, attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(fname, date_time=date)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF))

            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = pending.pop(info.filename, None)
                if data is None:
                    data = b"" if info.is_dir() else zin.read(info.filename)
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr,
                    info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
            for fname in sorted(pending):  # new files (malum item definitions)
                put(fname, pending[fname], ENTRY_TIME, 0o100644 << 16, False)
        with zipfile.ZipFile(out, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out, jar)
        print(f"PATCHED: {jar} ({', '.join(sorted(replacements))})")
        return 0
    finally:
        if out.exists():
            try:
                out.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: none of {sorted(OPS)} found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_inv_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
