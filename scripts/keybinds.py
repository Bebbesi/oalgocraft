#!/usr/bin/env python3
"""OalgoCraft default keybinds.

The ~400 mods ship many default keys on the same letter (R, V, G, H...). Keys that only act in a GUI, in a vehicle
or with specific armor/items held may share a key with gameplay keys; keys that act anywhere in the world must not
share one. OVERRIDES moves the colliding in-world keys to free keys or Alt/Ctrl combinations.

  python scripts/keybinds.py write            -> merges OVERRIDES into config/defaultoptions/keybindings.txt, which the
                                                Default Options mod applies on a fresh instance and uses for "Reset"
  python scripts/keybinds.py apply FILE        -> applies OVERRIDES to an existing options.txt (keeps other lines)
  python scripts/keybinds.py check FILE        -> lists remaining collisions between in-world keys (exit 1 if any)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_VERSION = 3955  # Minecraft 1.21.1

U = "key.keyboard.unknown"
OVERRIDES = {
    # S is "walk backwards"
    "key_key.immersiveengineering.magnetEquip": "key.keyboard.s:ALT",
    # R: Point Blank keeps reload on R
    "key_key.irons_spellbooks.spell_wheel": "key.keyboard.r:ALT",
    "key_quark.keybind.variant_selector": "key.keyboard.r:CONTROL",
    "key_key.ad_astra.open_radio": "key.keyboard.semicolon",
    "key_iris.keybind.reload": U,  # also available in the shader pack screen
    # V: Iron's Spellbooks keeps cast on V
    "key_key.voice_chat": "key.keyboard.v:ALT",
    "key_supplementaries.keybind.quiver": "key.keyboard.v:CONTROL",
    "key_key.ad_astra.toggle_suit_flight": "key.keyboard.f:ALT",
    "key_keybind.ironjetpacks.engine": "key.keyboard.e:ALT",
    # G: Curios keeps G
    "key_key.jetpack.toggle_active.description": "key.keyboard.g:CONTROL",
    # H: Accessories keeps H
    "key_key.mekanism.key_hud": "key.keyboard.h:ALT",
    "key_key.jetpack.toggle_hover.description": "key.keyboard.h:CONTROL",
    "key_keybind.ironjetpacks.hover": "key.keyboard.o:ALT",
    "key_pneumaticcraft.helmet.hack": "key.keyboard.p:ALT",
    "key_simplemagnets.keys.toggle": "key.keyboard.m:ALT",
    # MekaSuit modes: change them in the Module Tweaker (backslash) instead of four more letters
    "key_key.mekanism.head_mode": U,
    "key_key.mekanism.chest_mode": U,
    "key_key.mekanism.legs_mode": U,
    "key_key.mekanism.feet_mode": U,
    # J: Nourished diet screen keeps J
    "key_key.nourished.editDietScreen": "key.keyboard.j:ALT",
    # K: Iris shader toggle keeps K
    "key_quark.keybind.lock_rotation": "key.keyboard.k:ALT",
    # N: Mekanism item mode keeps N
    # U: secondary armor/voice toggles moved to Alt/Ctrl
    "key_key.mekanismadditions.voice": "key.keyboard.u:ALT",
    "key_pneumaticcraft.armor.options": "key.keyboard.u:CONTROL",
    # Y / Z: secondary utility keys moved to Alt
    "key_pneumaticcraft.helmet.debugging.drone": "key.keyboard.y:ALT",
    "key_quark.keybind.change_hotbar": "key.keyboard.z:ALT",
    # C: Ars Nouveau book keeps C
    "key_key.sophisticatedbackpacks.inventory_interaction": "key.keyboard.c:ALT",
    "key_chunkloaders.keys.open_screen": "key.keyboard.l:ALT",
    # , and . : Point Blank fire mode / scope keep them
    "key_keybind.ironjetpacks.decrement_throttle": "key.keyboard.comma:ALT",
    "key_keybind.ironjetpacks.increment_throttle": "key.keyboard.period:ALT",
    # Effortless Building modifiers moved to keypad *
    "key_key.effortlessbuilding.open_modifiers_screen": "key.keyboard.keypad.multiply",
    # Effortless Building polls the radial-menu key every client tick; left unbound (-1) it logs a GLFW
    # "Invalid key -1" error 20 times a second. Right Ctrl was the only free key that is easy to hold.
    "key_key.effortlessbuilding.open_radial_menu": "key.keyboard.right.control",
    # F1 is vanilla "hide HUD" (hard-coded, not a key mapping)
    "key_key.openManual": "key.keyboard.f1:ALT",
}

# Key mappings that act only inside a GUI, a vehicle/mount, or while a specific item/armor is held or worn, or are
# meant as modifiers. They may share keys with in-world keys without both firing.
CONTEXTUAL_PREFIXES = (
    "key_key.ftbquests.gui", "key_key.jei.", "key_key.craftingtweaks.", "key_key.sophisticatedcore.", "key_key.trashslot.",
    "key_key.refinedstorage.", "key_key.hexerei.", "key_key.sfm.", "key_key.ponder.", "key_key.wands.", "key_key.immersive_aircraft.",
    "key_key.immersive_machinery.", "key_key.createbigcannons.", "key_tfmg.", "key_key.the_bumblezone.", "key_key.aether.gravitite",
    "key_pneumaticcraft.boots.", "key_pneumaticcraft.chestplate.", "key_key.pointblack.", "key_create.keyinfo.", "key_dndesires.",
    "key_railways.", "key_keyinfo.copycats.", "key_key.ae2.", "key_key.extendedae.", "key_key.relics.", "key_legendarytooltips.",
    "key_key.jade.show_details", "key_key.nourished.showTooltipDetails", "key_key.mekanism.details", "key_key.mekanism.description",
    "key_key.mekanism.module_tweaker", "key_key.irons_spellbooks.spell_bar_modifier", "key_keybind.advancedperipherals.",
    "key_key.storagenetwork.", "key_key.extend", "key_key.retract", "key_key.nextDestination", "key_key.prevDestination",
    "key_key.mekanism.key_boost", "key_key.eidolon_repraised.open_docs", "key_key.ars_nouveau.open_documentation",
    "key_key.sophisticatedbackpacks.toggle_upgrade", "key_iris.keybind.shaderPackSelection",
)
# Shared keys that are intended (jump also triggers jump abilities, sneak/sprint are vanilla modifiers).
INTENDED = {"key.keyboard.space", "key.keyboard.left.shift", "key.keyboard.left.control", "key.keyboard.left.alt"}


def parse(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("key_") and ":" in line:
            name, value = line.split(":", 1)
            out[name] = value
    return out


def conflicts(binds: dict) -> dict:
    by_key = {}
    for name, value in binds.items():
        if value == U or value.startswith("key.mouse") or value.split(":")[0] in INTENDED:
            continue
        if name.startswith(CONTEXTUAL_PREFIXES):
            continue
        by_key.setdefault(value, []).append(name)
    return {k: v for k, v in by_key.items() if len(v) > 1}


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "config" / "defaultoptions" / "keybindings.txt"
    if cmd in ("apply", "write"):
        lines = path.read_text(encoding="utf-8").splitlines()
        seen = set()
        for i, line in enumerate(lines):
            name = line.split(":", 1)[0]
            if name in OVERRIDES:
                lines[i] = f"{name}:{OVERRIDES[name]}"
                seen.add(name)
        lines += [f"{k}:{v}" for k, v in OVERRIDES.items() if k not in seen]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"applied {len(OVERRIDES)} keybinds to {path}")
        return 0
    found = conflicts(parse(path))
    for key, names in sorted(found.items()):
        print(f"CONFLICT {key}: {' '.join(names)}")
    print("in-world keybind conflicts:", len(found))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
