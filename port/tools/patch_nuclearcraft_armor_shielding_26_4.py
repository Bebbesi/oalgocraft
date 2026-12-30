#!/usr/bin/env python3
"""Bring back the crafting recipes for radiation shielding on armour (nuclearcraftneohaul-26.4.jar).

NuclearCraft adds one recipe for each piece of armour and shielding to the recipe manager when a world opens. The recipes
of MC 26.4 cannot be changed at that point, so the port left them out, and Light, Medium and Heavy Radiation Shielding
could not be put on armour at all.

The patch adds one special recipe instead, like the one for shields and banners: a piece of armour and a shielding, in
any crafting grid. It keeps the enchantments, damage and name of the armour, follows NuclearCraft's config
(`radiation_shielding_level`, `radiation_shielding_default_recipes` and the lists), and only accepts a shielding that is
better than the one on the armour. As with all special recipes, recipe viewers do not list it.

Applying the patch compiles a class, so it needs the libraries folder of an installed game (OALGO_GAME_LIBRARIES).

--check JAR      exit code 0 only if the patch is in the jar; never writes
--apply JAR      patch the jar in place; a second run changes nothing
--self-test JAR  apply to copies and check that the patch is idempotent and deterministic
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

from jar_tools import (
    find_asm_jars,
    find_game_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

REGISTRATION = "com/nred/nuclearcraft/registration/RecipeSerializerRegistration.class"
RECIPE_CLASS = "com/nred/nuclearcraft/radiation/OalgoArmorShieldingRecipe.class"
RECIPE_JSON = "data/nuclearcraftneohaul/recipe/oalgo_armor_radiation_shielding.json"
TARGETS = [REGISTRATION, RECIPE_CLASS, RECIPE_JSON]

RECIPE_SOURCE = r"""
package com.nred.nuclearcraft.radiation;

import com.mojang.serialization.MapCodec;
import com.nred.nuclearcraft.capability.radiation.resistance.RadiationResistanceItem;
import com.nred.nuclearcraft.config.NCConfig;
import com.nred.nuclearcraft.registration.DataComponentRegistration;
import com.nred.nuclearcraft.registration.Registers;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CustomRecipe;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.level.Level;

/** A piece of armour and a radiation shielding make the same piece of armour with that shielding. */
public final class OalgoArmorShieldingRecipe extends CustomRecipe {
    private static final OalgoArmorShieldingRecipe INSTANCE = new OalgoArmorShieldingRecipe();
    private static final RecipeSerializer<OalgoArmorShieldingRecipe> SERIALIZER =
            new RecipeSerializer<>(MapCodec.unit(INSTANCE), StreamCodec.unit(INSTANCE));

    public static void register() {
        Registers.RECIPE_SERIALIZERS.register("oalgo_armor_shielding", () -> SERIALIZER);
    }

    private static RadiationResistanceItem resistance(ItemStack armor) {
        RadiationResistanceItem now = armor.get(DataComponentRegistration.RADIATION_RESISTANCE_ITEM.get());
        return now == null ? new RadiationResistanceItem(0.0) : now;
    }

    @Override
    public boolean matches(CraftingInput input, Level level) {
        return !assemble(input).isEmpty();
    }

    @Override
    public ItemStack assemble(CraftingInput input) {
        if (input.ingredientCount() != 2) return ItemStack.EMPTY;
        ItemStack armor = ItemStack.EMPTY;
        int tier = -1;
        for (int slot = 0; slot < input.size(); slot++) {
            ItemStack stack = input.getItem(slot);
            if (stack.isEmpty()) continue;
            int found = RadArmor.getShieldingTier(stack);
            if (found >= 0) tier = found;
            else armor = stack;
        }
        if (tier < 0 || !RadArmor.canApplyShielding(armor)) return ItemStack.EMPTY;
        RadiationResistanceItem now = resistance(armor);
        double shielding = NCConfig.radiation_shielding_level[tier];
        if (shielding <= now.getShieldingRadResistance()) return ItemStack.EMPTY;
        ItemStack result = armor.copyWithCount(1);
        result.set(DataComponentRegistration.RADIATION_RESISTANCE_ITEM.get(),
                new RadiationResistanceItem(now.getBaseRadResistance(), shielding));
        return result;
    }

    @Override
    public RecipeSerializer<OalgoArmorShieldingRecipe> getSerializer() {
        return SERIALIZER;
    }
}
"""

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

/** Registers the recipe in RecipeSerializerRegistration.init(), which the mod calls while it is constructed. */
public class PatchRegistration {
    static final String RECIPE = "com/nred/nuclearcraft/radiation/OalgoArmorShieldingRecipe";

    public static void main(String[] args) throws Exception {
        Path file = Path.of(args[0]);
        ClassNode node = new ClassNode();
        new ClassReader(Files.readAllBytes(file)).accept(node, 0);
        for (MethodNode method : node.methods) {
            if (!method.name.equals("init") || !method.desc.equals("()V")) continue;
            for (AbstractInsnNode insn : method.instructions)
                if (insn instanceof MethodInsnNode call && call.owner.equals(RECIPE)) return;
            method.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, RECIPE, "register", "()V", false));
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(file, writer.toByteArray());
            System.out.println("PENDING");
            return;
        }
        throw new IllegalStateException("RecipeSerializerRegistration.init() not found");
    }
}
"""


def run(*command: str) -> str:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{Path(command[0]).name} failed:\n{result.stdout}\n{result.stderr}")
    return result.stdout


def pending(jar: Path, asm_cp: str) -> dict[str, bytes]:
    """The parts of the patch that the jar does not have yet, without the recipe class itself."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(jar) as archive:
        tmp, names, parts = Path(folder), set(archive.namelist()), {}
        (tmp / "Registration.class").write_bytes(archive.read(REGISTRATION))
        (tmp / "PatchRegistration.java").write_text(JAVA_SOURCE, encoding="utf-8")
        run(javac, "-cp", asm_cp, "-d", str(tmp), str(tmp / "PatchRegistration.java"))
        if "PENDING" in run(java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchRegistration", str(tmp / "Registration.class")):
            parts[REGISTRATION] = (tmp / "Registration.class").read_bytes()
        if RECIPE_CLASS not in names:
            parts[RECIPE_CLASS] = b""
        if RECIPE_JSON not in names:
            parts[RECIPE_JSON] = b'{\n  "type": "nuclearcraftneohaul:oalgo_armor_shielding"\n}\n'
        return parts


def recipe_class(jar: Path) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "OalgoArmorShieldingRecipe.java"
        source.write_text(RECIPE_SOURCE, encoding="utf-8")
        run(find_java_tools()[0], "-nowarn", "-proc:none", "-g:none", "--release", "25", "-encoding", "UTF-8",
            "-cp", os.pathsep.join((str(jar), find_game_classpath())), "-d", folder, str(source))
        return (Path(folder) / RECIPE_CLASS).read_bytes()


def write_jar(jar: Path, parts: dict[str, bytes]) -> None:
    """Replace or add entries. The jar changes only when all of it has worked."""
    work = jar.with_name(jar.name + ".work")
    try:
        shutil.copy2(jar, work)
        with zipfile.ZipFile(work, "a") as archive:
            present = set(archive.namelist())
            for name in sorted(set(parts) - present):
                info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, parts[name])
        rewrite_jar_atomic(work, {name: data for name, data in parts.items() if name in present})
        verify_zip_integrity(work)
        os.replace(work, jar)
    finally:
        work.unlink(missing_ok=True)


def apply(jar: Path, asm_cp: str) -> bool:
    new = pending(jar, asm_cp)
    if RECIPE_CLASS in new:
        new[RECIPE_CLASS] = recipe_class(jar)
    if new:
        write_jar(jar, new)
    return bool(new)


def self_test(jar: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        first, second = Path(folder) / "first.jar", Path(folder) / "second.jar"
        shutil.copy2(jar, first)
        shutil.copy2(jar, second)
        changed = apply(first, asm_cp)
        digest = sha256_file(first)
        idempotent = not apply(first, asm_cp) and sha256_file(first) == digest
        apply(second, asm_cp)
        deterministic = sha256_file(second) == digest
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(first) as new:
            other = [n for n in old.namelist() if n not in TARGETS and old.read(n) != new.read(n)]
            same_names = old.namelist() == [n for n in new.namelist() if n in old.namelist()]
        print(f"SELF_TEST: changed={changed} IDEM={idempotent} DET={deterministic} names={same_names} other={other}")
        return 0 if idempotent and deterministic and same_names and not other else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("--check", "--apply", "--self-test"):
        mode.add_argument(name, action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()
    if not args.jar.is_file():
        print(f"{args.jar}: no such jar", file=sys.stderr)
        return 2
    asm_cp = os.pathsep.join(str(path) for path in find_asm_jars(args.asm_dir))
    if args.self_test:
        return self_test(args.jar, asm_cp)
    if args.check:
        missing = bool(pending(args.jar, asm_cp))
        print(f"{'PENDING' if missing else 'OK'}: {args.jar.name}")
        return 1 if missing else 0
    print(f"{'PATCHED' if apply(args.jar, asm_cp) else 'UNCHANGED'}: {args.jar.name} sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
