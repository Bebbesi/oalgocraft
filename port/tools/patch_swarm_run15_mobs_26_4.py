#!/usr/bin/env python3
"""Swarm Run 15 (MC 26.4) join, mob crash and mob texture patcher (N31-N37).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Classes are edited with OW2 ASM and verified with CheckClassAdapter. Each jar is rewritten once, atomically;
STORED entries stay STORED. Missing jars or an unexpected class shape are errors (rc 2), not silent skips.

  N31  irons_spellbooks, ftb-quests: command argument types without equals/hashCode are never equal to each
       other, so the client was disconnected while joining a world. Adds both methods (the types hold no state).
  N32  environmental (slabfish), upgrade_aquatic (glow squid): AtlasManager.getAtlasOrThrow wants the atlas
       definition id, not its texture id; the renderer crashed as soon as the mob was visible.
  N33  geckolib: addGeckolibData/hasGeckolibData in two render state mixins used a private map while reads go
       through getDataMap(), which mods override, ending in a NullPointerException. Without these
       overrides the GeoRenderState defaults go through getDataMap().
  N34  GeckoLib 5.6 only loads assets/<ns>/geckolib/{models,animations}. Copies the old geo/ and animations/ files
       there. The second ".json" is intended: GeckoLib strips one suffix, so the loaded key equals the requested id.
  N35  Vanilla entity textures moved in 26.4: updates the path constants in the classes that use them. Also points
       four ars_nouveau mobs at an existing default texture; dyed Drygmy, Wixie and Whirlisprig therefore show the
       default colour.
  N36  mowziesmobs ItemLayer: updateForNonLiving(.., null) dereferenced the null entity (Ferrous Wroughtnaut).
       Uses updateForTopItem with no level and no owner.
  N37  goety: 59 hurtServer overrides, and 6 helpers they use (5 shielded guards, Enderling water damage), called
       super.hurtOrSimulate, which calls hurtServer again: endless recursion (StackOverflowError) when the mob is
       damaged. Calls super.hurtServer instead.

Usage:
    python port/tools/patch_swarm_run15_mobs_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run15_mobs_26_4.py --check <mods_dir> [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import copy
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ENTRY_TIME = (2024, 1, 1, 0, 0, 0)

IRONS = "irons_spellbooks-26.4-3.16.4.jar"
MOWZIES = "mowziesmobs-26.4-1.8.2.jar"
ARS = "ars_nouveau-26.4-5.14.0.jar"
GOETY = "goety-3.2.3.jar"

# jar -> [(operation, class, number of sites)]
CLASS_OPS = {
    IRONS: [("identity", "io/redspace/ironsspellbooks/command/SpellArgument", 1)],
    "ftb-quests-neoforge-2604.0.10.jar": [("identity", "dev/ftb/mods/ftbquests/command/ChangeProgressArgument", 1)],
    "environmental-26.4-5.1.0.jar": [
        ("atlas", "com/teamabnormals/environmental/client/resources/SlabfishSpriteUploader", 1)],
    "upgrade_aquatic-26.4-7.0.4.jar": [
        ("atlas", "com/teamabnormals/upgrade_aquatic/client/GlowSquidSpriteUploader", 2)],
    "geckolib-neoforge-26.4-5.6-alpha-1.jar": [
        ("renderstate", "com/geckolib/mixin/client/EntityRenderStateMixin", 2),
        ("renderstate", "com/geckolib/mixin/client/BlockEntityRenderStateMixin", 2)],
    MOWZIES: [("itemlayer", "com/bobmowzie/mowziesmobs/client/render/entity/layer/ItemLayer", 1)],
}
GOETY_SITES = 66

# jar -> number of geo/ and animations/ files
GECKO_FILES = {
    "aces_spell_utils-26.4-1.2.7.5.jar": 1,
    "ars_additions-26.4-21.3.0.jar": 2,
    ARS: 132,
    "cataclysm_spellbooks-26.4-1.1.11.jar": 46,
    IRONS: 51,
    "mekanism_turrets-26.4-2.2.4.jar": 8,
    MOWZIES: 38,
    "ntgl-26.4-3.1.8.jar": 51,
    "ProductiveBees-Suite-26.4.jar": 14,
}

TEX = "textures/entity/"
_BLAZE = ("blaze.png", "blaze/blaze.png")
_BEAM = ("guardian_beam.png", "guardian/guardian_beam.png")
_PHANTOM = ("phantom.png", "phantom/phantom.png")
_TRADER = ("wandering_trader.png", "wandering_trader/wandering_trader.png")
_WITCH = ("witch.png", "witch/witch.png")
_ARROW = ("projectiles/tipped_arrow.png", "projectiles/arrow_tipped.png")
_STARBUNCLE = ("starbuncle.png", "starbuncle_orange.png")
# jar -> simple class name -> [(old, new)] under textures/entity/
TEXTURES = {
    GOETY: {
        "BlazeServantRenderer": [_BLAZE],
        "Doppelganger": [("steve.png", "player/wide/steve.png")],
        "ElderGuardianServantRenderer": [("guardian_elder.png", "guardian/guardian_elder.png")],
        "GuardianServantRenderer": [("guardian.png", "guardian/guardian.png"), _BEAM],
        "HeavyArrowRenderer": [_ARROW],
        "PhantomServantRenderer$PhantomEyesLayer": [("phantom_eyes.png", "phantom/phantom_eyes.png")],
        "PhantomServantRenderer": [_PHANTOM],
        "PrismaBeamRenderer": [_BEAM],
        "PrisonerRenderer": [_TRADER],
        "WitchServantRenderer": [_WITCH],
    },
    "jegn-1.8.5+neoforge26.4.jar": {
        "PhantomGunnerGeoModel": [_PHANTOM],
        "TerrorPhantomGeoModel": [_PHANTOM],
        "TerrorPhantomRenderer$RenderState": [_PHANTOM],
    },
    "occultism-26.4-neoforge-1.272.1.jar": {"HeadlessFamiliarRenderer$HeadLayer": [_BLAZE, _TRADER, _WITCH]},
    "alexsmobs-2.2.3-neoforge+26.4.jar": {"RenderMimicOctopus": [_BEAM]},
    "aether-26.4-1.5.10-neoforge.jar": {"PhygRenderer": [("pig/pig_saddle.png", "equipment/pig_saddle/saddle.png")]},
    "L_Enders_Cataclysm-26.4-3.33.jar": {
        "RendererAltar_of_Amethyst": [("beacon_beam.png", "beacon/beacon_beam.png")]},
    "TinkersConstruct-26.4-3.12.1-port.11.jar": {"WorldClientEvents": [_BLAZE]},
    "Draconic-Evolution-26.4-3.1.4.9999.jar": {"DraconicArrowRenderer": [_ARROW]},
    "Quark-26.4-4.1-490.jar": {
        "VariantAnimalTexturesModule$Client": [
            ("cow/cow.png", "cow/cow_temperate.png"), ("pig/pig.png", "pig/pig_temperate.png"),
            ("chicken.png", "chicken/chicken_temperate.png")]},
    ARS: {
        "DrygmyModel": [("drygmy.png", "drygmy_brown.png")],
        "WixieModel": [("wixie.png", "wixie_blue.png")],
        "WhirlisprigModel": [("whirlisprig.png", "whirlisprig_summer.png")],
        "FamiliarStarbyModel": [_STARBUNCLE],
        "StarbuncleModel": [_STARBUNCLE],
        "StarbuncleRenderer": [_STARBUNCLE],
    },
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

/** Args: operation, class file, operation, class file, ... Rewrites changed files, prints the sites changed by each. */
public final class SwarmRun15 {
    static final String ID = "Lnet/minecraft/resources/Identifier;";
    static final String LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String HURT = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/damagesource/DamageSource;F)Z";
    static final String TOP_ITEM = "(Lnet/minecraft/client/renderer/item/ItemStackRenderState;"
            + "Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemDisplayContext;"
            + "Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/ItemOwner;I)V";

    public static void main(String[] a) throws Exception {
        for (int i = 0; i < a.length; i += 2) {
            Path p = Path.of(a[i + 1]);
            ClassReader r = new ClassReader(Files.readAllBytes(p));
            ClassNode c = new ClassNode();
            r.accept(c, 0);
            int n = switch (a[i]) {
                case "identity" -> identity(c);
                case "atlas" -> atlas(c);
                case "renderstate" -> renderState(c);
                case "itemlayer" -> itemLayer(c);
                case "hurt" -> hurt(c);
                default -> throw new IllegalArgumentException(a[i]);
            };
            if (n > 0) {
                ClassWriter w = new ClassWriter(r, ClassWriter.COMPUTE_MAXS);
                c.accept(w);
                byte[] b = w.toByteArray();
                new ClassReader(b).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                Files.write(p, b);
            }
            System.out.println(n);
        }
    }

    static int identity(ClassNode c) {
        if (c.fields.stream().anyMatch(f -> (f.access & Opcodes.ACC_STATIC) == 0))
            throw new IllegalStateException(c.name + " has instance state");
        boolean eq = c.methods.stream().anyMatch(m -> m.name.equals("equals") && m.desc.equals("(Ljava/lang/Object;)Z"));
        boolean hash = c.methods.stream().anyMatch(m -> m.name.equals("hashCode") && m.desc.equals("()I"));
        if (eq != hash) throw new IllegalStateException(c.name + " has only one of equals/hashCode");
        if (eq) return 0;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, c.name));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        c.methods.add(m);
        m = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", "()I", null, null);
        m.instructions.add(new LdcInsnNode(c.name.hashCode()));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        c.methods.add(m);
        return 1;
    }

    static int atlas(ClassNode c) {
        int n = 0;
        boolean definition = c.fields.stream().anyMatch(f -> f.name.equals("ATLAS_DEFINITION") && f.desc.equals(ID));
        for (MethodNode m : c.methods)
            for (AbstractInsnNode i : m.instructions.toArray())
                if (i instanceof MethodInsnNode k && k.name.equals("getAtlasOrThrow")
                        && i.getPrevious() instanceof FieldInsnNode f && f.name.equals("ATLAS_LOCATION")) {
                    if (definition) {
                        f.name = "ATLAS_DEFINITION";
                    } else {
                        m.instructions.insertBefore(f, new LdcInsnNode("slabfish"));
                        m.instructions.set(f, new MethodInsnNode(Opcodes.INVOKESTATIC,
                                "com/teamabnormals/environmental/core/Environmental", "location",
                                "(Ljava/lang/String;)" + ID, false));
                    }
                    n++;
                }
        return n;
    }

    static int renderState(ClassNode c) {
        int before = c.methods.size();
        c.methods.removeIf(m -> m.name.equals("addGeckolibData") || m.name.equals("hasGeckolibData"));
        return before - c.methods.size();
    }

    static int itemLayer(ClassNode c) {
        int n = 0;
        for (MethodNode m : c.methods)
            for (AbstractInsnNode i : m.instructions.toArray())
                if (i instanceof MethodInsnNode k && k.name.equals("updateForNonLiving")
                        && i.getPrevious().getOpcode() == Opcodes.ACONST_NULL) {
                    m.instructions.insertBefore(i, new InsnNode(Opcodes.ACONST_NULL));
                    m.instructions.insertBefore(i, new InsnNode(Opcodes.ICONST_0));
                    k.name = "updateForTopItem";
                    k.desc = TOP_ITEM;
                    n++;
                }
        return n;
    }

    static int hurt(ClassNode c) {
        int n = 0;
        for (MethodNode m : c.methods) {
            boolean direct = m.name.equals("hurtServer") && m.desc.equals(HURT);
            // helpers called by hurtServer, without the level among their parameters
            if (!direct && !m.name.startsWith("lambda$hurtServer$") && !m.name.equals("hurtWithCleanWater")) continue;
            for (AbstractInsnNode i : m.instructions.toArray())
                if (i instanceof MethodInsnNode k && k.getOpcode() == Opcodes.INVOKESPECIAL
                        && k.name.equals("hurtOrSimulate")) {
                    int v = m.maxLocals;  // the level goes under the two arguments already on the stack
                    m.maxLocals += 2;
                    InsnList s = new InsnList();
                    s.add(new VarInsnNode(Opcodes.FSTORE, v));
                    s.add(new VarInsnNode(Opcodes.ASTORE, v + 1));
                    if (direct) {
                        s.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    } else {
                        s.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        s.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, c.name, "level",
                                "()Lnet/minecraft/world/level/Level;", false));
                        s.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL));
                    }
                    s.add(new VarInsnNode(Opcodes.ALOAD, v + 1));
                    s.add(new VarInsnNode(Opcodes.FLOAD, v));
                    m.instructions.insertBefore(k, s);
                    k.name = "hurtServer";
                    k.desc = HURT;
                    n++;
                }
        }
        return n;
    }
}
"""


class PatchError(Exception):
    pass


def _asm_jars(asm_dir: str | None) -> list[Path]:
    if asm_dir:
        root = Path(asm_dir)
    else:
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else Path.home() / "AppData" / "Local"
        root = base / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"
    jars = sorted(p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name)
    if not jars:
        raise PatchError(f"no OW2 ASM jars under {root}")
    return jars


def _java() -> str:
    """A JDK (not a JRE): the patcher runs as a single source file."""
    exe = "java.exe" if os.name == "nt" else "java"
    homes = [Path(os.environ["JAVA_HOME"])] if os.environ.get("JAVA_HOME") else []
    for var in ("ProgramFiles", "ProgramW6432"):
        if os.environ.get(var):
            homes += sorted((Path(os.environ[var]) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True)
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / exe.replace("java", "javac")).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("no JDK found, set JAVA_HOME")
    return found


def run_class_ops(jobs: list[tuple[str, bytes]], asm_dir: str | None) -> list[tuple[int, bytes]]:
    """[(operation, class bytes)] -> [(sites changed, class bytes)]"""
    with tempfile.TemporaryDirectory(prefix="swarm_run15_") as td:
        tmp = Path(td)
        (tmp / "SwarmRun15.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        lines = []
        for i, (op, data) in enumerate(jobs):
            (tmp / f"{i}.class").write_bytes(data)
            lines += [op, f"{i}.class"]
        cp = os.pathsep.join(str(p.resolve()) for p in _asm_jars(asm_dir))
        res = subprocess.run([_java(), "-cp", cp, "SwarmRun15.java", *lines], capture_output=True, cwd=tmp)
        if res.returncode:
            raise PatchError("class patcher failed:\n" + res.stderr.decode("utf-8", "replace"))
        counts = [int(x) for x in res.stdout.split()]
        return [(n, (tmp / f"{i}.class").read_bytes()) for i, n in enumerate(counts)]


def _expect(what: str, changed: int, total: int) -> int:
    if changed not in (0, total):
        raise PatchError(f"{what}: {changed} sites need the fix, expected {total} (or 0 when patched)")
    return changed


# The id GeckoLib 5.6-alpha-1 gives to a loaded resource.
_GECKO_PREFIX = re.compile(r"^(geckolib/)((animations/)|(models/))?")
_GECKO_SUFFIX = re.compile(r"((\.geo)|((\.animation)s?))?(\.json)$")


def gecko_key(path: str) -> str:
    return _GECKO_SUFFIX.sub("", _GECKO_PREFIX.sub("", path, count=1), count=1)


def gecko_copies(entries: dict[str, bytes]) -> tuple[int, dict[str, bytes]]:
    """(number of old files, missing copies)"""
    found, missing = 0, {}
    for name in sorted(entries):
        m = re.match(r"assets/([^/]+)/((geo|animations)/.+\.json)$", name)
        if not m:
            continue
        found += 1
        path = f"geckolib/{'models' if m[3] == 'geo' else 'animations'}/{m[2]}.json"
        if gecko_key(path) != m[2]:
            raise PatchError(f"{name}: GeckoLib would load the copy as {gecko_key(path)}")
        target = f"assets/{m[1]}/{path}"
        if entries.get(target) != entries[name]:
            missing[target] = entries[name]
    return found, missing


def _utf8(text: str) -> bytes:
    """A CONSTANT_Utf8 entry of the constant pool (ASCII text)."""
    return b"\x01" + struct.pack(">H", len(text)) + text.encode("ascii")


def fix_texture(data: bytes, old: str, new: str) -> bytes | None:
    """The class with the path constant changed, or None when it already has the new one."""
    for ns in ("", "minecraft:"):
        before, after = _utf8(ns + TEX + old), _utf8(ns + TEX + new)
        if data.count(before) == 1:
            return data.replace(before, after)
        if before not in data and after in data:
            return None
    raise PatchError(f"texture constant {old} not found")


def patch_jar(jar: Path, asm_dir: str | None, apply: bool) -> int:
    """Number of pending changes."""
    if not jar.is_file():
        raise PatchError(f"missing jar: {jar}")
    with zipfile.ZipFile(jar) as z:
        infos = [copy.copy(i) for i in z.infolist()]
        entries = {i.filename: z.read(i) for i in z.infolist()}
    updates: dict[str, bytes] = {}
    notes = []

    jobs = [(op, cls + ".class", sites) for op, cls, sites in CLASS_OPS.get(jar.name, [])]
    if jar.name == GOETY:
        jobs += [("hurt", n, 0) for n, b in entries.items() if n.endswith(".class") and b"hurtOrSimulate" in b]
    if jobs:
        missing = [n for _, n, _ in jobs if n not in entries]
        if missing:
            raise PatchError(f"{jar.name}: missing {missing}")
        results = run_class_ops([(op, entries[n]) for op, n, _ in jobs], asm_dir)
        if jar.name == GOETY:
            _expect(f"{jar.name} hurt", sum(n for n, _ in results), GOETY_SITES)
        for (op, name, sites), (n, data) in zip(jobs, results):
            if op != "hurt":
                _expect(f"{jar.name} {name}", n, sites)
            if n:
                updates[name] = data
        if updates:
            notes.append(f"{sum(n for n, _ in results)} site(s) in {len(updates)} class(es)")

    paths = 0
    for simple, pairs in TEXTURES.get(jar.name, {}).items():
        names = [n for n in entries if n.endswith(f"/{simple}.class")]
        if len(names) != 1:
            raise PatchError(f"{jar.name}: {len(names)} classes named {simple}")
        data = updates.get(names[0], entries[names[0]])
        for old, new in pairs:
            fixed = fix_texture(data, old, new)
            if jar.name == ARS and f"assets/ars_nouveau/{TEX}{new}" not in entries:
                raise PatchError(f"{jar.name}: no texture {new}")
            if fixed is not None:
                data, paths = fixed, paths + 1
        if data != entries[names[0]]:
            updates[names[0]] = data
    if paths:
        notes.append(f"{paths} texture path(s)")

    if jar.name in GECKO_FILES:
        found, copies = gecko_copies(entries)
        if found != GECKO_FILES[jar.name]:
            raise PatchError(f"{jar.name}: {found} GeckoLib files, expected {GECKO_FILES[jar.name]}")
        updates.update(copies)
        if copies:
            notes.append(f"{len(copies)} GeckoLib file(s)")

    if not updates:
        print(f"[OK] {jar.name}: up to date")
        return 0
    print(f"[{'PATCH' if apply else 'PENDING'}] {jar.name}: {', '.join(notes)}")
    if apply:
        write_jar(jar, infos, entries, updates)
    return len(updates)


def write_jar(jar: Path, infos: list[zipfile.ZipInfo], entries: dict[str, bytes], updates: dict[str, bytes]) -> None:
    tmp = jar.with_name(jar.name + ".swarmrun15.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
            for info in infos:
                name = info.filename
                if name in updates:
                    info.date_time = ENTRY_TIME
                out.writestr(info, updates.get(name, entries[name]), info.compress_type)
            for name in sorted(set(updates) - set(entries)):
                out.writestr(zipfile.ZipInfo(name, ENTRY_TIME), updates[name], zipfile.ZIP_DEFLATED)
        os.replace(tmp, jar)
    finally:
        tmp.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check the Swarm Run 15 join and mob fixes (N31-N37).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply the fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Report pending fixes in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to the OW2 ASM jars directory.")
    args = parser.parse_args(argv)
    mods = Path(args.apply or args.check)
    jars = sorted({*CLASS_OPS, *GECKO_FILES, *TEXTURES})
    pending, failed = 0, 0
    for name in jars:
        try:
            pending += bool(patch_jar(mods / name, args.asm_dir, bool(args.apply)))
        except PatchError as e:
            failed += 1
            print(f"ERROR: {e}", file=sys.stderr)
    print(f"Run15 {'apply' if args.apply else 'check'}: {len(jars)} jars, "
          f"{pending} {'patched' if args.apply else 'pending'}, {failed} failed")
    if failed:
        return 2
    return 1 if pending and not args.apply else 0


if __name__ == "__main__":
    raise SystemExit(main())
