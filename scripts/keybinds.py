#!/usr/bin/env python3
"""OalgoCraft default keybinds.

The ~500 mods ship many default keys on the same letter (R, V, G, H...). Keys that only act in a GUI, in a vehicle
or with specific armor/items held may share a key with gameplay keys; keys that act anywhere in the world must not
share one. OVERRIDES moves the colliding in-world keys to free keys or Alt/Ctrl combinations, and preserves essential
tooltip/details/modifier and vehicle dismount defaults so they are never left unbound.

  python scripts/keybinds.py write            -> merges OVERRIDES into config/defaultoptions/keybindings.txt, which the
                                                Default Options mod applies on a fresh instance and uses for "Reset"
  python scripts/keybinds.py apply FILE        -> applies OVERRIDES to an existing options.txt (keeps other lines)
  python scripts/keybinds.py check FILE        -> lists remaining collisions between in-world keys or missing essential
                                                tooltip/vehicle keys (exit 1 if any)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_VERSION = 5136  # Minecraft 26.4

U = "key.keyboard.unknown"
OVERRIDES = {
    # S is "walk backwards"
    "key_key.immersiveengineering.magnetEquip": "key.keyboard.s:ALT",
    # R: Point Blank keeps reload on R
    "key_key.irons_spellbooks.spell_wheel": "key.keyboard.r:ALT",
    "key_quark.keybind.variant_selector": "key.keyboard.r:CONTROL",
    "key_key.ad_astra.open_radio": "key.keyboard.semicolon",
    "key_iris.keybind.reload": U,  # also available in the shader pack screen
    # V: Simple Voice Chat GUI keeps V (Iron's Spellbooks cast is on Alt+X; easy_villagers.pick_up holds Alt+V)
    "key_key.voice_chat": "key.keyboard.v",
    "key_key.mute_microphone": "key.keyboard.m:SHIFT",
    "key_key.voicespells.toggle_listening": U,
    "key_key.ae2lt.dash": "key.keyboard.b:SHIFT",
    "key_supplementaries.keybind.quiver": "key.keyboard.v:CONTROL",
    "key_key.ad_astra.toggle_suit_flight": "key.keyboard.f:ALT",
    "key_keybind.ironjetpacks.engine": "key.keyboard.e:ALT",
    # G: Curios keeps G
    "key_key.jetpack.toggle_active.description": "key.keyboard.g:CONTROL",
    # H: Accessories keeps H
    "key_key.mekanism.key_hud": "key.keyboard.h:ALT",
    "key_key.jetpack.toggle_hover.description": "key.keyboard.h:CONTROL",
    # Alt+O is ae2.part_placement_opposite; Alt+P is voicespells.push_to_talk
    "key_keybind.ironjetpacks.hover": U,
    "key_pneumaticcraft.helmet.hack": U,
    "key_simplemagnets.keys.toggle": "key.keyboard.m:ALT",
    # MekaSuit modes: change them in the Module Tweaker (backslash) instead of four more letters
    "key_key.mekanism.head_mode": U,
    "key_key.mekanism.chest_mode": U,
    "key_key.mekanism.legs_mode": U,
    "key_key.mekanism.feet_mode": U,
    # J: Nourished diet screen keeps J; Alt+J is journeymap.map_toggle_alt
    "key_key.nourished.editDietScreen": U,
    # K: Puffish Skills keeps K; Iris shader toggle moves to F8 (free in vanilla MC 26.4 and pack mods;
    # works on ANSI/ISO/TKL layouts). Sky Aesthetics editor uses `/skyaesthetics editor`, so leave unbound.
    "key_iris.keybind.toggleShaders": "key.keyboard.f8",
    "key_quark.keybind.lock_rotation": "key.keyboard.k:ALT",
    "key_key.sky_aesthetics.open_editor": U,
    # N: Mekanism item mode keeps N; Ctrl+N is journeymap.create_waypoint
    # Alt+U is curios.open.desc; Ctrl+U is tacz.unload.desc; Alt+Y is easy_villagers.cycle_trades
    "key_key.mekanismadditions.voice": U,
    "key_pneumaticcraft.armor.options": U,
    "key_pneumaticcraft.helmet.debugging.drone": U,
    "key_quark.keybind.change_hotbar": "key.keyboard.z:ALT",
    # C: Ars Nouveau book keeps C
    "key_key.sophisticatedbackpacks.inventory_interaction": "key.keyboard.c:ALT",
    "key_chunkloaders.keys.open_screen": "key.keyboard.l:ALT",
    # , and . : Point Blank fire mode / scope keep them
    "key_keybind.ironjetpacks.decrement_throttle": "key.keyboard.comma:ALT",
    "key_keybind.ironjetpacks.increment_throttle": "key.keyboard.period:ALT",
    # Effortless Building: radial menu on Right Ctrl (prevents GLFW -1 tick spam), modifiers on keypad *,
    # undo/redo on Shift+Z / Shift+Y (free on all keyboards, including tenkeyless layouts)
    "key_key.effortlessbuilding.open_modifiers_screen": "key.keyboard.keypad.multiply",
    "key_key.effortlessbuilding.open_radial_menu": "key.keyboard.right.control",
    "key_key.effortlessbuilding.undo.desc": "key.keyboard.z:SHIFT",
    "key_key.effortlessbuilding.redo.desc": "key.keyboard.y:SHIFT",
    # F1 is vanilla "hide HUD" (hard-coded, not a key mapping)
    "key_key.openManual": "key.keyboard.f1:ALT",

    # --- Building Gadgets 2 & building tools (contextual: active only while holding the tool) ---
    # Building Gadgets 2 uses KeyConflictContextGadget (verified SDL3/HID defaults in KeyBindings.<clinit>).
    "key_key.buildinggadgets2.settings_menu": "key.keyboard.g",
    "key_key.buildinggadgets2.undo": "key.keyboard.u",
    "key_key.buildinggadgets2.anchor": "key.keyboard.h",
    "key_key.buildinggadgets2.range": "key.keyboard.r",
    # Open Parties and Claims: default G intercepts contextual G (Building Gadgets 2 radial menu);
    # main menu stays accessible via apostrophe, so unbind the redundant party-screen shortcut.
    "key_gui.xaero_pac_key_open_party_screen": U,
    # Building Wands (WandsModClient): active only while holding a wand; preserve pack grave.accent menu key.
    "key_key.wands.wand_menu": "key.keyboard.grave.accent",
    "key_key.wands.wand_mode": "key.keyboard.v",
    "key_key.wands.palette_menu": "key.keyboard.j",
    "key_key.wands.wand_action": "key.keyboard.h",
    "key_key.wands.wand_orientation": "key.keyboard.x",
    "key_key.wands.wand_invert": "key.keyboard.i",
    "key_key.wands.wand_fill_circle": "key.keyboard.k",
    "key_key.wands.wand_undo": "key.keyboard.u",
    "key_key.wands.wand_palette_mode": "key.keyboard.p",
    "key_key.wands.wand_rotate": "key.keyboard.r",
    "key_key.wands.toggle_stair_slab": "key.keyboard.period",
    "key_key.wands.area_diagonal_spread": "key.keyboard.comma",
    "key_key.wands.inc_sel_block": "key.keyboard.z",
    "key_key.wands.clear_wand": "key.keyboard.c",
    "key_key.wands.pin": "key.keyboard.g",
    "key_key.wands.cycle_palette": "key.keyboard.n",
    "key_key.wands.blueprint": "key.keyboard.b",
    # Contextual building modifiers (Create Copycats/Railways/Encased & FramedBlocks)
    "key_keyinfo.copycats.fill_copycat": "key.keyboard.left.alt",
    "key_railways.keyinfo.bogey_menu": "key.keyboard.left.alt",
    "key_railways.keyinfo.cycle_menu": "key.keyboard.left.alt",
    "key_createcasing.keyinfo.material_selector": "key.keyboard.left.alt",
    "key_framedblocks.key.unlock_state_cycle": "key.keyboard.left.control",

    # --- Essential tooltip, description, documentation, and contextual UI/tool modifiers ---
    # Verified against live MC 26.4 mod defaults (SDL3/HID scancodes). Never leave these unbound.
    "key_key.mekanism.details": "key.keyboard.left.shift",
    "key_key.mekanism.description": "key.keyboard.left.alt",
    "key_key.mekanism.module_tweaker": "key.keyboard.backslash",
    "key_key.jade.show_details": "key.keyboard.left.shift",
    "key_key.nourished.showTooltipDetails": "key.keyboard.left.shift",
    "key_key.modularrouters.moduleInfo": "key.keyboard.c",
    "key_key.modularrouters.configure": "key.keyboard.c",
    "key_key.guideme.guide": "key.keyboard.g",
    "key_key.modonomicon.open_associated_entry": "key.keyboard.left.alt",
    "key_key.ars_nouveau.open_documentation": "key.keyboard.left.control",
    "key_create.keyinfo.shift_modifier": "key.keyboard.left.shift",
    "key_create.keyinfo.ctrl_modifier": "key.keyboard.left.control",
    "key_create.keyinfo.alt_modifier": "key.keyboard.left.alt",
    "key_create.keyinfo.toolbelt": "key.keyboard.left.alt",
    "key_create.keyinfo.toolmenu": "key.keyboard.left.alt",
    "key_key.ae2.mouse_wheel_item_modifier": "key.keyboard.left.shift",
    "key_key.sfm.label_gun.clear_modifier": "key.keyboard.left.shift",
    "key_key.sfm.label_gun.scroll_modifier": "key.keyboard.left.shift",
    "key_key.sfm.label_gun.pull_modifier": "key.keyboard.left.shift",
    "key_key.sfm.label_gun.pick_block_modifier": "key.keyboard.left.alt",
    "key_key.sfm.toggle_network_tool_overlay": "key.keyboard.left.alt",
    # These mods still give GLFW key codes as defaults; 26.4 reads them as other keys (E became F12, V keypad minus).
    "key_key.sfm.more_info": "key.keyboard.left.shift",
    "key_key.sfm.command_palette": "key.keyboard.k:CONTROL",
    "key_key.sfm.container_inspector.activation_key": "key.keyboard.i:CONTROL",
    "key_key.sfm.toggle_label_view_key": "key.keyboard.left.alt",
    "key_key.sfm.label_gun.contiguous_modifier": "key.keyboard.left.control",
    "key_key.sfm.label_gun.target_manager_modifier": "key.keyboard.right.alt",
    "key_key.sfm.text_editor.accept_intellisense": "key.keyboard.backslash",
    "key_key.sfm.manager.text_editor": "key.keyboard.e:CONTROL",
    "key_key.sfm.title_screen.text_editor": "key.keyboard.e:CONTROL",
    "key_key.valkyrienskies.ship_down": "key.keyboard.v",
    "key_key.valkyrienskies.ship_cruise": "key.keyboard.c",
    "key_key.pointblack.reload": "key.keyboard.r",
    "key_key.bloxysstructures.use_item_special": "key.keyboard.r",
    # Their letters (Z X C V B N M , . and G J C V) are all in use, so these get combinations that are free.
    **{f"key_key.macabre.eye_slot_{slot}": f"key.keyboard.{slot}:ALT" for slot in range(1, 10)},
    "key_key.advanced_ae.quantum_armor_config": "key.keyboard.comma:CONTROL",
    "key_key.advanced_ae.quantum_magnet_upgrade": "key.keyboard.g:ALT",
    "key_key.advanced_ae.quantum_auto_stock_upgrade": "key.keyboard.period:CONTROL",
    "key_key.advanced_ae.portable_workbench": "key.keyboard.b:CONTROL",
    "key_key.advanced_ae.pick_craft": "key.keyboard.n:ALT",
    "key_key.carry.desc": "key.keyboard.left.shift",

    # --- Vehicle / mount dismount and essential flight/movement defaults ---
    # Vehicle keys only fire while seated in a vehicle/armor; keep mod defaults bound.
    "key_key.immersive_aircraft.dismount": "key.keyboard.r",
    "key_key.immersive_aircraft.boost": "key.keyboard.b",
    "key_key.immersive_aircraft.free_look": "key.keyboard.left.alt",
    "key_key.immersive_aircraft.mouse_control": "key.keyboard.grave.accent",
    "key_key.immersive_machinery.action": "key.keyboard.h",
    "key_key.jeg.vehicle_dismount": "key.keyboard.left.alt",
    "key_key.jeg.vehicle_brake_descend": "key.keyboard.left.control",
    "key_key.jeg.vehicle_change_seat": "key.keyboard.b",
    "key_key.jeg.vehicle_free_look": "key.keyboard.c",
    "key_key.jeg.vehicle_switch_weapon": "key.keyboard.x",
    "key_key.jeg.vehicle_previous_weapon": "key.keyboard.z",
    "key_key.jeg.vehicle_deploy_decoy": "key.keyboard.g",
    "key_key.jeg.vehicle_seek": "key.keyboard.v",
    "key_key.jeg.vehicle_player_inventory": "key.keyboard.h",
    "key_key.ntgl.leave": "key.keyboard.g",
    "key_pneumaticcraft.boots.jet_boots": "key.keyboard.space",
    "key_key.aether.gravitite_jump_ability.desc": "key.keyboard.space",
    "key_key.mekanism.key_boost": "key.keyboard.left.control",
}

# Tooltip, documentation, modifier, building tool, and vehicle dismount keys that must never be unbound.
ESSENTIAL_KEYS = (
    "key_key.voice_chat",
    "key_key.mekanism.details",
    "key_key.mekanism.description",
    "key_key.mekanism.module_tweaker",
    "key_key.jade.show_details",
    "key_key.nourished.showTooltipDetails",
    "key_key.modularrouters.moduleInfo",
    "key_key.guideme.guide",
    "key_key.modonomicon.open_associated_entry",
    "key_key.ars_nouveau.open_documentation",
    "key_create.keyinfo.shift_modifier",
    "key_create.keyinfo.ctrl_modifier",
    "key_create.keyinfo.alt_modifier",
    "key_key.immersive_aircraft.dismount",
    "key_key.jeg.vehicle_dismount",
    "key_key.jeg.vehicle_brake_descend",
    "key_key.ntgl.leave",
    "key_key.buildinggadgets2.settings_menu",
    "key_key.buildinggadgets2.undo",
    "key_key.buildinggadgets2.anchor",
    "key_key.buildinggadgets2.range",
    "key_key.wands.wand_menu",
    "key_key.wands.wand_mode",
    "key_key.wands.wand_action",
    "key_key.wands.wand_undo",
    "key_key.wands.palette_menu",
    "key_key.wands.clear_wand",
    "key_key.effortlessbuilding.open_radial_menu",
    "key_key.effortlessbuilding.open_modifiers_screen",
    "key_key.effortlessbuilding.undo.desc",
    "key_key.effortlessbuilding.redo.desc",
    "key_keyinfo.copycats.fill_copycat",
    "key_railways.keyinfo.bogey_menu",
    "key_railways.keyinfo.cycle_menu",
    "key_createcasing.keyinfo.material_selector",
    "key_framedblocks.key.unlock_state_cycle",
)

# Key mappings that act only inside a GUI, a vehicle/mount, or while a specific item/armor is held or worn, or are
# meant as modifiers. They may share keys with in-world keys without both firing.
CONTEXTUAL_PREFIXES = (
    "key_key.ftbquests.gui", "key_key.jei.", "key_key.craftingtweaks.", "key_key.sophisticatedcore.", "key_key.trashslot.",
    "key_key.refinedstorage.", "key_key.hexerei.", "key_key.sfm.", "key_key.ponder.", "key_key.wands.", "key_key.buildinggadgets2.",
    "key_key.immersive_aircraft.", "key_key.immersive_machinery.", "key_key.jeg.vehicle_", "key_key.ntgl.leave",
    "key_key.createbigcannons.", "key_tfmg.", "key_key.the_bumblezone.", "key_key.aether.gravitite",
    "key_pneumaticcraft.boots.", "key_pneumaticcraft.chestplate.", "key_key.pointblack.", "key_create.keyinfo.",
    "key_createcasing.keyinfo.", "key_dndesires.", "key_railways.", "key_keyinfo.copycats.", "key_key.ae2.",
    "key_key.extendedae.", "key_key.relics.", "key_legendarytooltips.", "key_key.jade.show_details",
    "key_key.nourished.showTooltipDetails", "key_key.mekanism.details", "key_key.mekanism.description",
    "key_key.mekanism.module_tweaker", "key_key.irons_spellbooks.spell_bar_modifier", "key_keybind.advancedperipherals.",
    "key_key.storagenetwork.", "key_key.extend", "key_key.retract", "key_key.nextDestination", "key_key.prevDestination",
    "key_key.mekanism.key_boost", "key_key.eidolon_repraised.open_docs", "key_key.ars_nouveau.open_documentation",
    "key_key.sophisticatedbackpacks.toggle_upgrade", "key_iris.keybind.shaderPackSelection",
    "key_key.valkyrienskies.", "key_key.bloxysstructures.", "key_key.modularrouters.",
    "key_key.guideme.", "key_key.modonomicon.", "key_key.carry.",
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


def unbound_essential(binds: dict) -> list:
    return [k for k in ESSENTIAL_KEYS if binds.get(k) == U]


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
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"applied {len(OVERRIDES)} keybinds to {path}")
        return 0
    binds = parse(path)
    found = conflicts(binds)
    missing = unbound_essential(binds)
    for key, names in sorted(found.items()):
        print(f"CONFLICT {key}: {' '.join(names)}")
    for name in missing:
        print(f"UNBOUND_ESSENTIAL {name}")
    print("in-world keybind conflicts:", len(found))
    print("unbound essential tooltip/vehicle keys:", len(missing))
    return 1 if (found or missing) else 0


if __name__ == "__main__":
    raise SystemExit(main())
