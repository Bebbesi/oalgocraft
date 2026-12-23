#!/usr/bin/env python3
"""Deterministic Zero-Warn Track 2 patcher for MC 26.4 / NeoForge 26.4 JARs.

Fixes:
  1. --target abnormals (merged-suites-v4/Abnormals-Suite-26.4.jar):
       com/teamabnormals/blueprint/core/mixin/EntityMixin#lambda$read$0 ->
       downgrade Blueprint.LOGGER.warn("Received NBT for unknown Tracked Data: {}", id)
       to Logger.debug (eliminates 52x Blueprint WARNs for uninstalled optional mods such as
       savage_and_ravage / caverns_and_chasms).
  2. Binary structure .nbt schema upgrades across 5 suites (exact NBT parser/writer):
       a) Remove obsolete `caelus:fall_flying` entries from entity `Attributes`/`attributes` lists
       b) Upgrade legacy entity attribute IDs (`forge:entity_gravity` -> `minecraft:gravity`,
          `forge:step_height_addition` -> `minecraft:step_height`,
          `forge:swim_speed` -> `neoforge:swim_speed`, and MC 1.20/1.21
          `minecraft:{generic,horse,player,zombie}.*` -> flat MC 26.4 `minecraft:*`)
       c) Upgrade `neoforge:attachments` `TAG_Byte("supplementaries:antique_ink", v)` to
          `TAG_Compound("supplementaries:antique_ink", {antique_ink: v})` (453x WARNs)
       d) Upgrade `minecraft:decorated_pot` `sherds` list entries `"minecraft:air"` ->
          `"minecraft:brick"` (8x DecoratedPotBlockEntity WARNs)
     Targets:
     - --target worldgen       (merged-suites-v5 & v4/Worldgen-Suite-26.4.jar)
     - --target twilightforest (merged-suites-v4/TwilightForest-Suite-26.4.jar, promoted from v3)
     - --target ironsspells    (merged-suites-v5/IronsSpellbooks-Suite-26.4.jar)
     - --target cc             (merged-suites-v4/CC-Suite-26.4.jar, promoted from v3)

Bytecode target uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only.
"""

from __future__ import annotations

import argparse
import gzip
import io
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

ZIP_FIXED_DATE = (2026, 1, 1, 0, 0, 0)
SIG_EXTS = (".SF", ".RSA", ".DSA", ".EC")

ABNORMALS_CLASS = "com/teamabnormals/blueprint/core/mixin/EntityMixin.class"

ATTR_REMOVALS = frozenset({"caelus:fall_flying"})
ATTR_RENAMES = {
    "forge:entity_gravity": "minecraft:gravity",
    "forge:step_height_addition": "minecraft:step_height",
    "forge:swim_speed": "neoforge:swim_speed",
    "minecraft:generic.armor": "minecraft:armor",
    "minecraft:generic.armor_toughness": "minecraft:armor_toughness",
    "minecraft:generic.attack_damage": "minecraft:attack_damage",
    "minecraft:generic.attack_knockback": "minecraft:attack_knockback",
    "minecraft:generic.attack_speed": "minecraft:attack_speed",
    "minecraft:generic.burning_time": "minecraft:burning_time",
    "minecraft:generic.explosion_knockback_resistance": "minecraft:explosion_knockback_resistance",
    "minecraft:generic.fall_damage_multiplier": "minecraft:fall_damage_multiplier",
    "minecraft:generic.flying_speed": "minecraft:flying_speed",
    "minecraft:generic.follow_range": "minecraft:follow_range",
    "minecraft:generic.gravity": "minecraft:gravity",
    "minecraft:generic.jump_strength": "minecraft:jump_strength",
    "minecraft:generic.knockback_resistance": "minecraft:knockback_resistance",
    "minecraft:generic.luck": "minecraft:luck",
    "minecraft:generic.max_absorption": "minecraft:max_absorption",
    "minecraft:generic.max_health": "minecraft:max_health",
    "minecraft:generic.movement_efficiency": "minecraft:movement_efficiency",
    "minecraft:generic.movement_speed": "minecraft:movement_speed",
    "minecraft:generic.oxygen_bonus": "minecraft:oxygen_bonus",
    "minecraft:generic.safe_fall_distance": "minecraft:safe_fall_distance",
    "minecraft:generic.scale": "minecraft:scale",
    "minecraft:generic.step_height": "minecraft:step_height",
    "minecraft:generic.water_movement_efficiency": "minecraft:water_movement_efficiency",
    "minecraft:horse.jump_strength": "minecraft:jump_strength",
    "minecraft:player.block_break_speed": "minecraft:block_break_speed",
    "minecraft:player.block_interaction_range": "minecraft:block_interaction_range",
    "minecraft:player.entity_interaction_range": "minecraft:entity_interaction_range",
    "minecraft:player.mining_efficiency": "minecraft:mining_efficiency",
    "minecraft:player.sneaking_speed": "minecraft:sneaking_speed",
    "minecraft:player.submerged_mining_speed": "minecraft:submerged_mining_speed",
    "minecraft:player.sweeping_damage_ratio": "minecraft:sweeping_damage_ratio",
    "minecraft:zombie.spawn_reinforcements": "minecraft:spawn_reinforcements",
}

NBT_FAST_BYTES = (
    b"caelus:fall_flying",
    b"forge:entity_gravity",
    b"forge:step_height_addition",
    b"forge:swim_speed",
    b"minecraft:generic.",
    b"minecraft:horse.",
    b"minecraft:player.",
    b"minecraft:zombie.",
    b"\x01\x00\x1bsupplementaries:antique_ink",
    b"decorated_pot",
)

NBT_TARGET_ANCHORS: dict[str, str] = {
    "worldgen": "data/dungeons_arise/structure/abandoned_temple/illusioner_0.nbt",
    "twilightforest": "data/twilight_treehouses/structure/treehouse_abode/treehouse_abode_0.nbt",
    "ironsspells": "data/irons_spellbooks/structure/catacombs/room/double_storage.nbt",
    "cc": "data/advancedperipherals/structure/villages/scientist_savanna.nbt",
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;

public final class Track2BlueprintWarnPatcher implements Opcodes {
    private static final String CLS_ENTITY_MIXIN = "com/teamabnormals/blueprint/core/mixin/EntityMixin";
    private static final String MSG = "Received NBT for unknown Tracked Data: {}";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: Track2BlueprintWarnPatcher <check|apply> <classFile>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path p = Path.of(args[1]);
        if (!Files.isRegularFile(p)) {
            System.err.println("Missing class: " + p);
            System.exit(2);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!CLS_ENTITY_MIXIN.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }
        int unpatched = 0;
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            boolean sawMsg = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && MSG.equals(ldc.cst)) {
                    sawMsg = true;
                } else if (sawMsg
                        && n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEINTERFACE
                        && "org/apache/logging/log4j/Logger".equals(mi.owner)
                        && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)) {
                    if ("warn".equals(mi.name)) {
                        unpatched++;
                        if (apply) {
                            mi.name = "debug";
                        }
                    } else if ("debug".equals(mi.name)) {
                        patched++;
                    }
                    sawMsg = false;
                }
            }
        }
        if (unpatched + patched == 0) {
            System.err.println("Precondition failed: Blueprint unknown Tracked Data logger call not found");
            System.exit(2);
        }
        if (!apply) {
            System.exit(unpatched > 0 ? 1 : 0);
        }
        if (unpatched > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(p, cw.toByteArray());
        }
        System.out.println("ASM_PATCHED=" + unpatched);
    }
}
"""

# ---------------- Minimal Exact Binary NBT Codec (TAG_End=0 .. TAG_Long_Array=12) ----------------

TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


def _read_exact(buf: io.BytesIO, n: int) -> bytes:
    b = buf.read(n)
    if len(b) != n:
        raise ValueError(f"Unexpected EOF reading {n} bytes (got {len(b)})")
    return b


def _read_str(buf: io.BytesIO) -> bytes:
    (length,) = struct.unpack(">H", _read_exact(buf, 2))
    return _read_exact(buf, length)


def _write_str(out: io.BytesIO, raw: bytes) -> None:
    out.write(struct.pack(">H", len(raw)))
    out.write(raw)


def _read_payload(buf: io.BytesIO, tag_type: int):
    if tag_type == TAG_BYTE:
        return _read_exact(buf, 1)
    if tag_type == TAG_SHORT:
        return _read_exact(buf, 2)
    if tag_type == TAG_INT:
        return _read_exact(buf, 4)
    if tag_type == TAG_LONG:
        return _read_exact(buf, 8)
    if tag_type == TAG_FLOAT:
        return _read_exact(buf, 4)
    if tag_type == TAG_DOUBLE:
        return _read_exact(buf, 8)
    if tag_type == TAG_BYTE_ARRAY:
        (n,) = struct.unpack(">i", _read_exact(buf, 4))
        return _read_exact(buf, n)
    if tag_type == TAG_STRING:
        return _read_str(buf)
    if tag_type == TAG_LIST:
        elem_type = _read_exact(buf, 1)[0]
        (n,) = struct.unpack(">i", _read_exact(buf, 4))
        items = [_read_payload(buf, elem_type) for _ in range(n)]
        return (elem_type, items)
    if tag_type == TAG_COMPOUND:
        entries: list[tuple[int, bytes, object]] = []
        while True:
            t = _read_exact(buf, 1)[0]
            if t == TAG_END:
                break
            name = _read_str(buf)
            val = _read_payload(buf, t)
            entries.append((t, name, val))
        return entries
    if tag_type == TAG_INT_ARRAY:
        (n,) = struct.unpack(">i", _read_exact(buf, 4))
        return _read_exact(buf, n * 4)
    if tag_type == TAG_LONG_ARRAY:
        (n,) = struct.unpack(">i", _read_exact(buf, 4))
        return _read_exact(buf, n * 8)
    raise ValueError(f"Unsupported NBT tag type: {tag_type}")


def _write_payload(out: io.BytesIO, tag_type: int, val) -> None:
    if tag_type in (TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG, TAG_FLOAT, TAG_DOUBLE):
        out.write(val)
    elif tag_type == TAG_BYTE_ARRAY:
        out.write(struct.pack(">i", len(val)))
        out.write(val)
    elif tag_type == TAG_STRING:
        _write_str(out, val)
    elif tag_type == TAG_LIST:
        elem_type, items = val
        out.write(bytes([elem_type]))
        out.write(struct.pack(">i", len(items)))
        for item in items:
            _write_payload(out, elem_type, item)
    elif tag_type == TAG_COMPOUND:
        for t, name, v in val:
            out.write(bytes([t]))
            _write_str(out, name)
            _write_payload(out, t, v)
        out.write(b"\x00")
    elif tag_type == TAG_INT_ARRAY:
        out.write(struct.pack(">i", len(val) // 4))
        out.write(val)
    elif tag_type == TAG_LONG_ARRAY:
        out.write(struct.pack(">i", len(val) // 8))
        out.write(val)
    else:
        raise ValueError(f"Unsupported NBT tag type: {tag_type}")


def read_nbt_root(raw: bytes) -> tuple[int, bytes, object]:
    buf = io.BytesIO(raw)
    root_type = _read_exact(buf, 1)[0]
    if root_type != TAG_COMPOUND:
        raise ValueError(f"Expected root TAG_Compound (10), got {root_type}")
    root_name = _read_str(buf)
    root_val = _read_payload(buf, root_type)
    if buf.tell() != len(raw):
        raise ValueError(f"Trailing bytes in NBT: {len(raw) - buf.tell()}")
    return root_type, root_name, root_val


def write_nbt_root(root_type: int, root_name: bytes, root_val: object) -> bytes:
    out = io.BytesIO()
    out.write(bytes([root_type]))
    _write_str(out, root_name)
    _write_payload(out, root_type, root_val)
    return out.getvalue()


def _clean_attr_list(items: list[list[tuple[int, bytes, object]]]) -> tuple[list[list[tuple[int, bytes, object]]], int]:
    changes = 0
    out_items = []
    for comp in items:
        remove_comp = False
        new_comp = []
        for t, name, val in comp:
            if t == TAG_STRING and name in (b"Name", b"id"):
                s = val.decode("utf-8", "strict")
                if s in ATTR_REMOVALS:
                    remove_comp = True
                    changes += 1
                    break
                if s in ATTR_RENAMES:
                    new_comp.append((t, name, ATTR_RENAMES[s].encode("utf-8")))
                    changes += 1
                    continue
            new_comp.append((t, name, val))
        if not remove_comp:
            out_items.append(new_comp)
    return out_items, changes


def _walk_nbt(tag_type: int, val) -> int:
    changes = 0
    if tag_type == TAG_COMPOUND:
        is_decorated_pot = any(
            t == TAG_STRING and name == b"id" and v == b"minecraft:decorated_pot" for t, name, v in val
        )
        for i, (t, name, v) in enumerate(val):
            # 1. Entity Attributes / attributes list
            if t == TAG_LIST and name in (b"Attributes", b"attributes"):
                elem_type, items = v
                if elem_type == TAG_COMPOUND:
                    new_items, c = _clean_attr_list(items)
                    if c > 0:
                        val[i] = (t, name, (elem_type, new_items))
                        changes += c
                        continue
            # 2. neoforge:attachments -> TAG_Byte("supplementaries:antique_ink", b) -> TAG_Compound({antique_ink: b})
            if t == TAG_COMPOUND and name == b"neoforge:attachments":
                for j, (at, aname, aval) in enumerate(v):
                    if at == TAG_BYTE and aname == b"supplementaries:antique_ink":
                        v[j] = (TAG_COMPOUND, aname, [(TAG_BYTE, b"antique_ink", aval)])
                        changes += 1
                changes += _walk_nbt(t, v)
                continue
            # 3. minecraft:decorated_pot -> sherds containing "minecraft:air" -> "minecraft:brick"
            if is_decorated_pot and t == TAG_LIST and name == b"sherds":
                elem_type, items = v
                if elem_type == TAG_STRING:
                    new_sherds = []
                    sc = 0
                    for s_bytes in items:
                        if s_bytes == b"minecraft:air":
                            new_sherds.append(b"minecraft:brick")
                            sc += 1
                        else:
                            new_sherds.append(s_bytes)
                    if sc > 0:
                        val[i] = (t, name, (elem_type, new_sherds))
                        changes += sc
                        continue
            changes += _walk_nbt(t, v)
    elif tag_type == TAG_LIST:
        elem_type, items = val
        if elem_type in (TAG_COMPOUND, TAG_LIST):
            for item in items:
                changes += _walk_nbt(elem_type, item)
    return changes


def patch_nbt_bytes(raw_entry: bytes) -> tuple[bytes, int]:
    is_gz = raw_entry[:2] == b"\x1f\x8b"
    dec = gzip.decompress(raw_entry) if is_gz else raw_entry
    if not any(b in dec for b in NBT_FAST_BYTES):
        return raw_entry, 0
    root_type, root_name, root_val = read_nbt_root(dec)
    changes = _walk_nbt(root_type, root_val)
    if changes == 0:
        return raw_entry, 0
    new_dec = write_nbt_root(root_type, root_name, root_val)
    new_raw = gzip.compress(new_dec, compresslevel=9, mtime=0) if is_gz else new_dec
    return new_raw, changes


# ---------------- JAR & ASM Helpers ----------------

def _ver_key(p: pathlib.Path) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", p.stem))


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    roots: list[pathlib.Path] = []
    if asm_dir:
        roots.append(asm_dir)
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        roots.append(pathlib.Path(env_dir))
    home = pathlib.Path.home()
    roots.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            pathlib.Path(r"C:\oalgocraft\_build\asm"),
            pathlib.Path(r"C:\oalgocraft\port\tools\asm"),
        ]
    )
    needed = ("asm-", "asm-tree-", "asm-util-")
    found: dict[str, list[pathlib.Path]] = {k: [] for k in needed}
    for root in roots:
        if not root.exists():
            continue
        for jar in root.rglob("*.jar"):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for prefix in needed:
                if name.startswith(prefix) and re.fullmatch(re.escape(prefix) + r"\d+(?:\.\d+)*\.jar", name):
                    found[prefix].append(jar)
    result: list[pathlib.Path] = []
    for prefix in needed:
        cands = sorted(set(found[prefix]), key=_ver_key, reverse=True)
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 ASM JAR matching {prefix}*.jar")
        result.append(cands[0])
    return result


def find_jdk_bin(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    adoptium = pathlib.Path(r"C:\Program Files\Eclipse Adoptium")
    if adoptium.exists():
        cands = sorted(adoptium.rglob(f"{tool}{ext}"), reverse=True)
        if cands:
            return str(cands[0])
    w = shutil.which(tool)
    if w:
        return w
    raise FileNotFoundError(f"Could not locate {tool}")


def is_signature_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(SIG_EXTS)


def rewrite_jar(src_jar: pathlib.Path, dst_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    dst_jar.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".track2_", suffix=".jar", dir=str(dst_jar.parent))
    os.close(fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name, zin.read(name))
                new_info = zipfile.ZipInfo(filename=name, date_time=ZIP_FIXED_DATE)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                elif name.endswith("/"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = info.compress_type
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
        os.replace(tmp_path, dst_jar)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def handle_abnormals(
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if ABNORMALS_CLASS not in z.namelist():
            sys.stderr.write(f"Precondition failed: missing {ABNORMALS_CLASS} in {jar_path}\n")
            return 2
        orig = z.read(ABNORMALS_CLASS)

    asm_jars = find_asm_jars(asm_dir)
    javac = find_jdk_bin("javac")
    java = find_jdk_bin("java")
    cp_sep = ";" if os.name == "nt" else ":"
    cp_asm = cp_sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="track2_asm_") as td:
        tdir = pathlib.Path(td)
        src_file = tdir / "Track2BlueprintWarnPatcher.java"
        src_file.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cls_file = tdir / "EntityMixin.class"
        cls_file.write_bytes(orig)

        comp = subprocess.run(
            [javac, "--release", "21", "-cp", cp_asm, "-d", str(tdir), str(src_file)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        mode = "check" if check_only else "apply"
        run = subprocess.run(
            [java, "-cp", f"{tdir}{cp_sep}{cp_asm}", "Track2BlueprintWarnPatcher", mode, str(cls_file)],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if check_only or run.returncode != 0:
            return run.returncode

        updated = cls_file.read_bytes()
        if updated != orig or jar_path.resolve() != out_path.resolve():
            rewrite_jar(jar_path, out_path, {ABNORMALS_CLASS: updated} if updated != orig else {})
    return 0


def handle_nbt_target(
    target: str,
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
) -> int:
    anchor = NBT_TARGET_ANCHORS[target]
    replacements: dict[str, bytes] = {}
    total_changes = 0
    total_files = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if anchor not in names:
            sys.stderr.write(f"Precondition failed: missing anchor {anchor} in {jar_path}\n")
            return 2
        for n in sorted(names):
            if not n.endswith(".nbt"):
                continue
            raw = z.read(n)
            try:
                new_raw, changes = patch_nbt_bytes(raw)
            except Exception as exc:
                sys.stderr.write(f"Precondition failed: could not parse NBT {n}: {exc}\n")
                return 2
            if changes > 0:
                total_files += 1
                total_changes += changes
                replacements[n] = new_raw

    if check_only:
        print(f"CHECK[{target}] pending_files={total_files} pending_edits={total_changes}")
        return 1 if total_files > 0 else 0
    if replacements or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, replacements)
    print(f"PATCHED[{target}] files={total_files} edits={total_changes}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-Warn Track 2 Blueprint & legacy NBT schema patcher.")
    parser.add_argument(
        "--target",
        required=True,
        choices=("abnormals", "worldgen", "twilightforest", "ironsspells", "cc"),
        help="Target suite JAR",
    )
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition fail)")
    parser.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--asm-dir", type=pathlib.Path, help="Directory containing OW2 ASM 9.x JARs")
    parser.add_argument("jar", type=pathlib.Path, help="Input JAR path")
    args = parser.parse_args()

    if not args.jar.is_file():
        sys.stderr.write(f"Precondition failed: JAR not found: {args.jar}\n")
        return 2
    out_path = args.output if args.output else args.jar
    if args.target == "abnormals":
        return handle_abnormals(args.jar, out_path, args.check, args.asm_dir)
    return handle_nbt_target(args.target, args.jar, out_path, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
