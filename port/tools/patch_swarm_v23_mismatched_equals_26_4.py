#!/usr/bin/env python3
"""Fix comparisons of two different types that ported mods left behind, for MC 26.4.

Bug: newer versions of Minecraft changed the type of many values, for example BuiltInLootTables now holds ResourceKeys
and RecipeHolder.id() returns one. Object.equals takes anything, so identifier.equals(resourceKey) still compiles, but
it is always false. The same goes for List.contains. What players lose:

- Ice and Fire: manuscripts and silver never show up in chests of vanilla structures. The method that adds them is also
  missing in the event list of the port (EventIndex), so this script adds it there.
- Malum: codex pages for spirit infusion and spirit repair do not find their recipe.
- Create Ore Excavation: the vein finder never finds the vein of a recipe.
- Antique Atlas: a new marker for the same nether portal on every trip.
- Bosses of Mass Destruction: the obsidilith and the gauntlet are not immune to poison, wither and the like.
- Occultism: advancements for one certain ritual are never granted.
- Industrial Foregoing: plastic does not turn conveyors sticky, the infinity trident refuses its enchantments.
- Construction wands: water and lava buckets are not recognized.
- Steam 'n' Rails: the conductor whistle does not find an existing schedule for its station.
- Cluttered: willow vines do not continue from the vine above.
- Environmental: slabfish conditions for a type never match.
- Supplementaries and Traveler's Titles: a speaker sends empty messages, a waystone title is shown again and again.

Fix: convert one side, so that both have the same type.

Usage:
  patch_swarm_v23_mismatched_equals_26_4.py --jar mods/IceAndFire-Suite-26.4.jar
  patch_swarm_v23_mismatched_equals_26_4.py --jar mods/IceAndFire-Suite-26.4.jar --check

--jar can be repeated. Each jar must hold at least one of the classes in SITES.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: a class does not look as expected, the jar was not changed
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

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# Class -> method, rule (see the Java source), how many comparisons.
SITES = {
    "com/github/alexthe666/iceandfire/event/ServerEvents": ("onChestGenerated", "ID_KEY", 17),
    "dev/vladeezyy/iceandfire/bus/EventIndex": ("register", "REGISTER_LOOT", 1),
    "com/cerbon/bosses_of_mass_destruction/entity/util/EffectsImmunity": ("canBeAffected", "CONTAINS_HOLDER", 1),
    "com/klikli_dev/occultism/common/advancement/RitualTrigger$TriggerInstance": ("matches", "ID_KEY", 1),
    "com/sammy/malum/client/screen/codex/pages/recipe/SpiritInfusionPage": ("lambda$fromId$0", "KEY_ID", 1),
    "com/sammy/malum/client/screen/codex/pages/recipe/SpiritRepairPage": ("lambda$fromId$0", "KEY_ID", 1),
    "com/tom/createores/util/RandomSpreadGenerator": ("locate", "KEY_ID", 1),
    "hunternif/mc/impl/atlas/marker/NetherPortalWatcher": ("addPortalMarkerIfNone", "ID_TEXT", 1),
    "com/railwayteam/railways/content/conductor/whistle/ConductorWhistleFlagBlockEntity":
        ("lazyTick", "OPTIONAL_TEXT", 1),
    "com/buuz135/industrial/block/transportstorage/ConveyorBlock": ("useItemOn", "VALUE_HOLDER", 1),
    "com/buuz135/industrial/item/infinity/item/ItemInfinityTrident": ("supportsEnchantment", "HOLDER_KEY", 3),
    "net/nicguzzo/wands/wand/Wand": ("detect_bucket", "ITEM_KEY", 2),
    "net/redchujelly/cluttered/block/custom/WillowVinesBlock": ("getStateForPlacement", "STATE_BLOCK", 1),
    "com/teamabnormals/environmental/common/slabfish/condition/SlabfishTypeCondition": ("test", "ID_HOLDER", 1),
    "com/yungnickyoung/minecraft/travelerstitles/services/NeoForgeWaystonesCompatHelper":
        ("updateWaystoneTitle", "COMPONENT_TEXT", 1),
    "net/mehvahdjukaar/supplementaries/common/block/tiles/SpeakerBlockTile": ("sendMessage", "COMPONENT_TEXT", 1),
}

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import static org.objectweb.asm.Opcodes.*;

public final class PatchMismatchedEquals {
    private static final String OBJECT = "java/lang/Object", OPTIONAL = "java/util/Optional", TEXT = "java/lang/String";
    private static final String ID = "net/minecraft/resources/Identifier", KEY = "net/minecraft/resources/ResourceKey";
    private static final String HOLDER = "net/minecraft/core/Holder", ITEM = "net/minecraft/world/item/Item";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String STATE = "net/minecraft/world/level/block/state/BlockState";

    private static AbstractInsnNode previousCode(AbstractInsnNode node) {
        do node = node.getPrevious(); while (node != null && node.getOpcode() < 0);
        return node;
    }

    /** The type an instruction leaves on the stack, as far as it says so itself. */
    private static String produced(AbstractInsnNode node) {
        return switch (node) {
            case FieldInsnNode f -> Type.getType(f.desc).getInternalName();
            case MethodInsnNode m when Type.getReturnType(m.desc).getSort() == Type.OBJECT ->
                    Type.getReturnType(m.desc).getInternalName();
            case LdcInsnNode l when l.cst instanceof String -> TEXT;
            case null, default -> "";
        };
    }

    private static boolean matches(String rule, MethodInsnNode equals) {
        String argument = produced(previousCode(equals));
        return switch (rule) {
            case "ID_KEY" -> equals.owner.equals(ID) && argument.equals(KEY);
            case "ID_TEXT" -> equals.owner.equals(ID) && argument.equals(TEXT);
            case "ID_HOLDER" -> equals.owner.equals(ID) && argument.equals(HOLDER);
            case "ITEM_KEY" -> argument.equals(KEY);
            case "VALUE_HOLDER" -> argument.startsWith("net/neoforged/neoforge/registries/Deferred");
            case "HOLDER_KEY" -> equals.owner.equals(HOLDER) && argument.equals(KEY);
            case "OPTIONAL_TEXT" -> equals.owner.equals(OPTIONAL) && argument.equals(TEXT);
            case "COMPONENT_TEXT" -> equals.owner.equals(COMPONENT) && argument.equals(TEXT);
            case "STATE_BLOCK" -> equals.owner.equals(STATE);
            case "CONTAINS_HOLDER" -> false;
            case "KEY_ID" -> equals.owner.equals(OBJECT); // the only comparison in these methods
            default -> throw new IllegalArgumentException(rule);
        };
    }

    private static MethodInsnNode call(int opcode, String owner, String name, String desc) {
        return new MethodInsnNode(opcode, owner, name, desc, opcode == INVOKEINTERFACE);
    }

    /** Stack at the start: left, right. A swap is fine, because equals gives the same answer both ways. */
    private static InsnList comparison(String rule) {
        InsnList code = new InsnList();
        MethodInsnNode equals = call(INVOKEVIRTUAL, OBJECT, "equals", "(Ljava/lang/Object;)Z");
        InsnNode swap = new InsnNode(SWAP);
        switch (rule) {
            case "ID_KEY" -> { // id.equals(key.identifier())
                code.add(call(INVOKEVIRTUAL, KEY, "identifier", "()L" + ID + ";"));
                code.add(equals);
            }
            case "KEY_ID" -> { // id.equals(key.identifier())
                code.add(swap);
                code.add(call(INVOKEVIRTUAL, KEY, "identifier", "()L" + ID + ";"));
                code.add(equals);
            }
            case "ID_TEXT" -> { // id.equals(Identifier.parse(text))
                code.add(call(INVOKESTATIC, ID, "parse", "(Ljava/lang/String;)L" + ID + ";"));
                code.add(equals);
            }
            case "ID_HOLDER" -> { // holder.is(id)
                code.add(swap);
                code.add(call(INVOKEINTERFACE, HOLDER, "is", "(L" + ID + ";)Z"));
            }
            case "ITEM_KEY" -> { // item.builtInRegistryHolder().is(key)
                code.add(swap);
                code.add(call(INVOKEVIRTUAL, ITEM, "builtInRegistryHolder", "()L" + HOLDER + "$Reference;"));
                code.add(new InsnNode(SWAP));
                code.add(call(INVOKEINTERFACE, HOLDER, "is", "(L" + KEY + ";)Z"));
            }
            case "VALUE_HOLDER" -> { // value.equals(holder.value())
                code.add(call(INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;"));
                code.add(equals);
            }
            case "HOLDER_KEY" -> code.add(call(INVOKEINTERFACE, HOLDER, "is", "(L" + KEY + ";)Z"));
            case "OPTIONAL_TEXT" -> { // text.equals(optional.orElse(""))
                code.add(swap);
                code.add(new LdcInsnNode(""));
                code.add(call(INVOKEVIRTUAL, OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;"));
                code.add(equals);
            }
            case "COMPONENT_TEXT" -> { // text.equals(component.getString())
                code.add(swap);
                code.add(call(INVOKEINTERFACE, COMPONENT, "getString", "()Ljava/lang/String;"));
                code.add(equals);
            }
            case "STATE_BLOCK" -> code.add(call(INVOKEVIRTUAL, STATE, "is", "(Ljava/lang/Object;)Z"));
            default -> throw new IllegalArgumentException(rule);
        }
        return code;
    }

    /** Only KEY_ID cannot tell a patched comparison by its types. */
    private static boolean isPatched(String rule, MethodInsnNode equals) {
        return rule.equals("KEY_ID") && previousCode(equals) instanceof MethodInsnNode m && m.name.equals("identifier")
                && previousCode(m).getOpcode() == SWAP;
    }

    /** Adds IafBus.add(LootTableLoadEvent.class, EventPriority.NORMAL, serverEvents::onChestGenerated). */
    private static int registerLoot(ClassNode node, String methodName) {
        String bus = "dev/vladeezyy/iceandfire/bus/", event = bus + "LootTableLoadEvent";
        for (MethodNode method : node.methods) {
            if (!method.name.equals(methodName)) continue;
            InvokeDynamicInsnNode last = null;
            AbstractInsnNode end = null;
            for (AbstractInsnNode insn : method.instructions) {
                if (insn instanceof LdcInsnNode l && l.cst.equals(Type.getObjectType(event))) return 0;
                if (insn instanceof InvokeDynamicInsnNode dynamic) last = dynamic;
                if (insn.getOpcode() == RETURN) end = insn;
            }
            if (last == null || end == null) return -1;
            Type handler = Type.getMethodType("(L" + event + ";)V");
            Handle target = new Handle(H_INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/event/ServerEvents",
                    "onChestGenerated", handler.getDescriptor(), false);
            InsnList code = new InsnList();
            code.add(new LdcInsnNode(Type.getObjectType(event)));
            code.add(new FieldInsnNode(GETSTATIC, bus + "EventPriority", "NORMAL", "L" + bus + "EventPriority;"));
            code.add(new VarInsnNode(ALOAD, 0));
            code.add(new InvokeDynamicInsnNode(last.name, last.desc, last.bsm, last.bsmArgs[0], target, handler));
            code.add(call(INVOKESTATIC, bus + "IafBus", "add",
                    "(Ljava/lang/Class;L" + bus + "EventPriority;Ljava/util/function/Consumer;)V"));
            method.instructions.insertBefore(end, code);
            return 1;
        }
        return -1;
    }

    private static int patch(ClassNode node, String methodName, String rule) {
        if (rule.equals("REGISTER_LOOT")) return registerLoot(node, methodName);
        int count = 0;
        for (MethodNode method : node.methods) {
            if (!method.name.equals(methodName)) continue;
            for (AbstractInsnNode insn : method.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode equals) || !equals.desc.equals("(Ljava/lang/Object;)Z")) continue;
                if (rule.equals("CONTAINS_HOLDER") && equals.name.equals("contains")
                        && produced(previousCode(equals)).equals(HOLDER)) { // list.contains(holder.value())
                    method.instructions.insertBefore(equals,
                            call(INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;"));
                    count++;
                }
                if (!equals.name.equals("equals")) continue;
                if (!matches(rule, equals) || isPatched(rule, equals)) continue;
                method.instructions.insert(equals, comparison(rule));
                method.instructions.remove(equals);
                count++;
            }
        }
        return count;
    }

    /** Arguments: before.class after.class method rule expected, repeated. */
    public static void main(String[] args) throws Exception {
        for (int i = 0; i < args.length; i += 5) {
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[i]))).accept(node, 0);
            int found = patch(node, args[i + 2], args[i + 3]), expected = Integer.parseInt(args[i + 4]);
            if (found == 0) continue;
            if (found != expected) {
                System.err.println("MISMATCH " + node.name + ": " + found + " comparisons, expected " + expected);
                System.exit(2);
            }
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(Path.of(args[i + 1]), writer.toByteArray());
        }
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 25)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots = [Path(d) for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")) if d]
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        # Both jars from one root and one version: mixing ASM versions fails at runtime.
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace the given entries and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                out = zipfile.ZipInfo(info.filename, info.date_time if data is None else FIXED_ZIP_TIME)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, zin.read(info) if data is None else data)
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(jar_path) as jar:
        names = set(jar.namelist())
        classes = {name: jar.read(name + ".class") for name in SITES if name + ".class" in names}
    if not classes:
        print(f"MISMATCH {jar_path.name}: none of the classes to patch", file=sys.stderr)
        return 2
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_mismatched_equals_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchMismatchedEquals.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([find_java_bin("javac"), "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        arguments, results = [], {}
        for number, (name, data) in enumerate(classes.items()):
            before, results[name] = tmp / f"{number}-before.class", tmp / f"{number}-after.class"
            before.write_bytes(data)
            arguments += [str(before), str(results[name]), *map(str, SITES[name])]
        code = subprocess.run([find_java_bin("java"), "-cp", os.pathsep.join((asm, str(tmp))), "PatchMismatchedEquals",
                               *arguments]).returncode
        if code != 0:
            return code
        patched = {name: path.read_bytes() for name, path in results.items() if path.is_file()}
    for name in classes:
        state = "ALREADY_PATCHED" if name not in patched else "UNPATCHED" if check_only else "PATCHED"
        print(f"{state} {jar_path.name}: {name}")
    if patched and not check_only:
        rewrite_jar(jar_path, {name + ".class": data for name, data in patched.items()})
    return 1 if patched and check_only else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fix comparisons of different types in ported mods.")
    parser.add_argument("--jar", required=True, action="append", type=Path, help="Path to a mod jar, can be repeated")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    status = 0
    for jar_path in args.jar:
        if not jar_path.is_file():
            print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
            return 1
        status = max(status, run(jar_path, args.check, args.asm_dir))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
