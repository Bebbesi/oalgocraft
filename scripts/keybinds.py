#!/usr/bin/env python3
"""OalgoCraft default keybinds.

The mods register about 750 keys, many of them on the same letters. BINDS and UNBOUND below are the pack's layout; every
key they do not name keeps its mod's default. The layout follows three rules, which `check` enforces:

- An always-active key (ALWAYS: it acts without a certain item, armour or vehicle) shares its key with nothing else that
  acts in the world. Keys that need different items may share one, so all guns reload on R.
- In the world, shortcuts use Alt. NeoForge drops the plain key while a combination on it matches, so Ctrl+R would stop R
  from reloading while the player sprints, and Shift+B would stop B from opening the backpack while they sneak.
- Ars Nouveau and the Supplementaries quiver ignore modifiers, so they get a key without one.

Players who changed a key keep all of theirs. The Default Options mod only sets keys that options.txt does not have yet,
and the launcher (KeybindMigration.cs) and `apply` update an options.txt only when it still is, key for key, a layout
that a release shipped.

  python scripts/keybinds.py write            -> writes config/defaultoptions/keybindings.txt from BINDS and UNBOUND
  python scripts/keybinds.py check [FILE]     -> checks the layout, or the options.txt of a real client; exit 1 on problems
  python scripts/keybinds.py apply FILE       -> moves an options.txt to this layout, unless its player changed a key
  python scripts/keybinds.py snapshot FILE    -> after mod updates: reads the mods' own defaults from the options.txt of a
                                                client that started without keybindings.txt and without options.txt
  python scripts/keybinds.py release TAG      -> before changing a layout that was released as TAG: remembers it
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = ROOT / "config" / "defaultoptions" / "keybindings.txt"
RELEASED = ROOT / "config" / "defaultoptions" / "released_keybinds.json"  # shipped: the launcher reads it
REGISTERED = ROOT / "scripts" / "keybinds_registered.json"  # every key of the client: [the mod's default, world or gui]
PREFIX = "key.keyboard."
U = PREFIX + "unknown"

BINDS = {
    # Always active: each of these keys has no other everyday action.
    "key.sophisticatedbackpacks.open_backpack": "b",
    "key.push_to_talk": "caps.lock",
    "key.journeymap.minimap_toggle_alt": "f10",
    "key.fbxskins.menu": "f6",
    "iris.keybind.toggleShaders": "f8",
    "key.mute_microphone": "f9",
    "key.nourished.openDietScreen": "j",
    "key.journeymap.map_toggle_alt": "m",
    "key.voice_chat": "v",
    "key.irons_spellbooks.spellbook_cast": "x",
    "justzoom.keybinds.keybind.zoom": "z",
    # Item, armour or held tool: G opens the menu of what you hold.
    "key.mekanism.module_tweaker": "backslash",
    "key.ars_nouveau.selection_hud": "g",
    "key.draconicevolution.tool_config": "g",
    "key.goety.focusCircle": "g",
    "key.arphex.power_bind": "h",
    "supplementaries.keybind.quiver": "h",
    "key.celestech.visor_alternar": "i",
    "key.celestech.implante_modo": "n",
    "key.immersivepetroleum.projector.flip": "n",
    "key.latexcraft.leash_release": "n",
    "key.ars_nouveau.open_book": "o",
    "key.linktablet.overlay_interact": "o",
    "key.celestech.visor_prospectar": "p",
    "key.draconicevolution.tool_modules": "p",
    "key.hostilenetworks.open_deep_learner": "p",
    "key.bloxysstructures.use_item_special": "r",
    "key.ad_astra.open_radio": "semicolon",
    "pneumaticcraft.chestplate.launcher": "semicolon",
    "justdirethings.key.toggle_tool": "u",
    "key.celestech.implante_impulso": "u",
    "key.voicespells.accept_suggestion": "y",
    # Guns: every gun mod uses the same keys, and each reacts only to its own guns.
    "key.jeg.launcher_mode": "comma",
    "key.ntgl.fire_select": "comma",
    "key.pointblack.firemode": "comma",
    "key.tacz.fire_select.desc": "comma",
    "key.ntgl.leave": "g",
    "key.taczaddon.switch_gun.desc": "g",
    "key.jeg.melee": "h",
    "key.ntgl.melee": "h",
    "key.tacz.melee.desc": "h",
    "key.jeg.attachments": "i",
    "key.ntgl.attachments": "i",
    "key.pointblack.attachments": "i",
    "key.tacz.refit.desc": "i",
    "key.jeg.drone_interact": "o",
    "key.ntgl.alt": "o",
    "key.pointblack.interact": "o",
    "key.tacz.interact.desc": "o",
    "key.ntgl.ammo_select": "period",
    "key.pointblack.scope_switch": "period",
    "key.tacz.zoom.desc": "period",
    "key.jeg.reload": "r",
    "key.ntgl.reload": "r",
    "key.pointblack.reload": "r",
    "key.tacz.reload.desc": "r",
    "key.ntgl.unload": "u",
    "key.tacz.unload.desc": "u",
    "key.tacz_tactical_breaching.toggle_nightstick_flashlight": "u",
    # Vehicles and mounts: kept off the always-active keys, which would fire as well.
    "key.dragon_strike": "c",
    "key.immersive_aircraft.boost": "c",
    "key.jeg.vehicle_free_look": "c",
    "key.jeg.vehicle_previous_weapon": "comma",
    "key.jeg.vehicle_deploy_decoy": "g",
    "key.immersive_aircraft.mouse_control": "grave.accent",
    "key.immersive_machinery.action": "h",
    "key.jeg.vehicle_player_inventory": "h",
    "key.jeg.vehicle_change_seat": "n",
    "key.jeg.vehicle_switch_weapon": "period",
    "key.immersive_aircraft.dismount": "r",
    "key.jeg.vehicle_seek": "y",
    # Building tools (only while holding one).
    "key.wands.area_diagonal_spread": "comma",
    "key.buildinggadgets2.settings_menu": "g",
    "key.wands.pin": "g",
    "key.wands.wand_menu": "grave.accent",
    "key.buildinggadgets2.anchor": "h",
    "key.wands.wand_action": "h",
    "key.wands.wand_invert": "i",
    "key.effortlessbuilding.open_modifiers_screen": "keypad.multiply",
    "key.effortlessbuilding.undo.desc": "left.bracket:ALT",
    "key.wands.cycle_palette": "n",
    "key.wands.wand_orientation": "o",
    "key.wands.palette_menu": "p",
    "key.wands.toggle_stair_slab": "period",
    "key.buildinggadgets2.range": "r",
    "key.wands.wand_rotate": "r",
    "key.effortlessbuilding.redo.desc": "right.bracket:ALT",
    "key.effortlessbuilding.open_radial_menu": "right.control",
    "key.buildinggadgets2.undo": "u",
    "key.wands.wand_undo": "u",
    "key.wands.wand_mode": "y",
    # Shortcuts. In the world only Alt is used: Ctrl (sprint) and Shift (sneak) are held during play.
    "key.macabre.eye_slot_1": "1:ALT",
    "key.macabre.eye_slot_2": "2:ALT",
    "key.macabre.eye_slot_3": "3:ALT",
    "key.macabre.eye_slot_4": "4:ALT",
    "key.macabre.eye_slot_5": "5:ALT",
    "key.macabre.eye_slot_6": "6:ALT",
    "key.macabre.eye_slot_7": "7:ALT",
    "key.macabre.eye_slot_8": "8:ALT",
    "key.macabre.eye_slot_9": "9:ALT",
    "key.ae2lt.open_config": "apostrophe:ALT",
    "key.unmountVehicle": "backslash:ALT",
    "key.sophisticatedbackpacks.inventory_interaction": "c:ALT",
    "keybind.ironjetpacks.decrement_throttle": "comma:ALT",
    "keybind.ironjetpacks.engine": "e:ALT",
    "key.ad_astra.toggle_suit_flight": "f:ALT",
    "key.advanced_ae.quantum_magnet_upgrade": "g:ALT",
    "key.mekanism.key_hud": "h:ALT",
    "simplemagnets.keys.toggle": "i:ALT",
    "key.nourished.openCommandCenter": "j:ALT",
    "quark.keybind.lock_rotation": "k:ALT",
    "chunkloaders.keys.open_screen": "l:ALT",
    "key.journeymap.fullscreen_waypoints": "m:ALT",
    "key.advanced_ae.quantum_armor_config": "minus:ALT",
    "key.journeymap.create_waypoint": "n:ALT",
    "key.ae2.part_placement_opposite": "o:ALT",
    "key.easy_villagers.pick_up": "p:ALT",
    "key.sfm.command_palette": "p:CONTROL",
    "keybind.ironjetpacks.increment_throttle": "period:ALT",
    "key.irons_spellbooks.spell_wheel": "r:ALT",
    "key.immersiveengineering.magnetEquip": "s:ALT",
    "pneumaticcraft.boots.kick": "semicolon:ALT",
    "key.advanced_ae.pick_craft": "slash:ALT",
    "quark.keybind.variant_selector": "t:ALT",
    "key.curios.open.desc": "u:ALT",
    "key.voicespells.push_to_talk": "v:ALT",
    "key.ae2lt.dash": "x:ALT",
    "key.easy_villagers.cycle_trades": "y:ALT",
    "quark.keybind.change_hotbar": "z:ALT",
    # Held modifiers and jump: sharing these is intended.
    "create.keyinfo.alt_modifier": "left.alt",
    "create.keyinfo.toolbelt": "left.alt",
    "create.keyinfo.toolmenu": "left.alt",
    "createcasing.keyinfo.material_selector": "left.alt",
    "key.immersive_aircraft.free_look": "left.alt",
    "key.jeg.vehicle_dismount": "left.alt",
    "key.modonomicon.open_associated_entry": "left.alt",
    "key.sfm.label_gun.pick_block_modifier": "left.alt",
    "key.sfm.toggle_label_view_key": "left.alt",
    "key.sfm.toggle_network_tool_overlay": "left.alt",
    "keyinfo.copycats.fill_copycat": "left.alt",
    "railways.keyinfo.bogey_menu": "left.alt",
    "railways.keyinfo.cycle_menu": "left.alt",
    "create.keyinfo.ctrl_modifier": "left.control",
    "framedblocks.key.unlock_state_cycle": "left.control",
    "key.ars_nouveau.open_documentation": "left.control",
    "key.dragon_down": "left.control",
    "key.jeg.vehicle_brake_descend": "left.control",
    "key.mekanism.key_boost": "left.control",
    "key.sfm.label_gun.contiguous_modifier": "left.control",
    "create.keyinfo.shift_modifier": "left.shift",
    "key.ae2.mouse_wheel_item_modifier": "left.shift",
    "key.aeroworks.joystick.free_camera": "left.shift",
    "key.carry.desc": "left.shift",
    "key.jade.show_details": "left.shift",
    "key.sfm.label_gun.clear_modifier": "left.shift",
    "key.sfm.label_gun.pull_modifier": "left.shift",
    "key.sfm.label_gun.scroll_modifier": "left.shift",
    "key.sfm.more_info": "left.shift",
    "key.sfm.label_gun.target_manager_modifier": "right.alt",
    "key.aether.gravitite_jump_ability.desc": "space",
    "pneumaticcraft.boots.jet_boots": "space",
    # Menus only.
    "key.sfm.text_editor.accept_intellisense": "backslash",
    "key.modularrouters.configure": "c",
    "key.modularrouters.moduleInfo": "c",
    "key.sfm.manager.text_editor": "e:CONTROL",
    "key.sfm.title_screen.text_editor": "e:CONTROL",
    "key.openManual": "f1:ALT",
    "key.guideme.guide": "g",
    "key.sfm.container_inspector.activation_key": "i:CONTROL",
    "key.mekanism.description": "left.alt",
    "key.mekanism.details": "left.shift",
    "key.nourished.showTooltipDetails": "left.shift",
}

# Not needed for play, or reachable another way (a button, a menu, a right click). Players can bind them in Controls.
UNBOUND = """
    Open configuration screen
    framedblocks.key.toggle_state_cycle
    gui.xaero_pac_key_open_party_screen
    iris.keybind.reload
    iris.keybind.shaderPackSelection
    justzoom.keybinds.keybind.open_options
    key.advanced_ae.portable_workbench
    key.advanced_ae.quantum_auto_stock_upgrade
    key.aether.invisibility_toggle.desc
    key.aether.open_accessories.desc
    key.ars_nouveau.head_curio_hotkey
    key.ars_nouveau.next_slot
    key.ars_nouveau.previous_slot
    key.avaritia.config
    key.avaritia.filter
    key.avaritia.neutron_ring
    key.cataclysm.ability
    key.cataclysm.boots_ability
    key.cataclysm.chestplate_ability
    key.cataclysm.helmet_ability
    key.createrailwaysnavigator.route_overlay_options
    key.deep_aether.slider_eye_ability
    key.deep_aether.stratus_dash_ability.desc
    key.deep_aether.toggle_skyjade_transparency
    key.deeperdarker.boost
    key.deeperdarker.transmit
    key.disable_voice_chat
    key.draconicevolution.place_item
    key.dungeonconfig.open
    key.enderio.toggle_magnet
    key.enderio.travel_staff
    key.extendedae.viewpattern
    key.fbxskins.open
    key.friends
    key.goety.activate_curio
    key.goety.bag
    key.goety.ceaseFire
    key.goety.dismiss
    key.goety.lich.laugh
    key.goety.lich.lichForm
    key.goety.lich.magnet
    key.goety.lich.nightVision
    key.goety.mount.freeRoam
    key.goety.mount.roar
    key.goety.wand
    key.goety.witch.brewBag
    key.goety.witch.brewCircle
    key.goety.witch.extractPotions
    key.goety.witch.robe
    key.hexerei.glasses_zoom
    key.hide_icons
    key.jade.narrate
    key.jdte.large_fuel_canister
    key.jdte.large_pocket_generator
    key.jdte.large_potion_canister
    key.jeg.inspect
    key.journeymap.hold_entity_names
    key.journeymap.minimap_preset
    key.journeymap.toggle_entity_names
    key.loadToolbarActivator
    key.mekanism.chest_mode
    key.mekanism.feet_mode
    key.mekanism.head_mode
    key.mekanism.legs_mode
    key.mekanismadditions.voice
    key.mekanismcurios.portableteleporter
    key.mekanismcurios.protableqio
    key.mekanismcurios.quickteleport
    key.nextDestination
    key.nourished.editDietScreen
    key.nourished.editHUD
    key.nourished.openItemEditor
    key.ntgl.inspect
    key.ntgl.key_tips
    key.occultism.backpack
    key.occultism.ender_bag
    key.occultism.storage_remote
    key.oritech.augment_screen
    key.otherPlayers
    key.pointblack.inspect
    key.prevDestination
    key.quickActions
    key.repeatRecipeOrTrade
    key.saveToolbarActivator
    key.sky_aesthetics.open_editor
    key.sophisticatedbackpacks.toggle_upgrade_1
    key.sophisticatedbackpacks.toggle_upgrade_2
    key.special_ability
    key.storagenetwork.collector_toggle
    key.storagenetwork.remote
    key.tacz.inspect.desc
    key.tacz.open_config.desc
    key.tconstruct.helmet_interact
    key.tconstruct.leggings_interact
    key.toastcontrol.clear
    key.toggleSpectatorShaderEffects
    key.toms_storage.open_terminal
    key.trashslot.delete_all
    key.trashslot.toggle
    key.twilightforest.item_display_map_cycle
    key.twilightforest.swap_hotbar
    key.twilightforest.zoom
    key.voice_chat_group
    key.voicespells.toggle_hud
    key.voicespells.toggle_listening
    key.wands.blueprint
    key.wands.clear_wand
    key.wands.inc_sel_block
    key.wands.wand_fill_circle
    key.wands.wand_palette_mode
    keybind.ironjetpacks.hover
    placebo.toggleTrails
    placebo.toggleWings
    pneumaticcraft.armor.options
    pneumaticcraft.helmet.debugging.drone
    pneumaticcraft.helmet.hack
    rechiseled.keys.open_chisel
"""
UNBOUND = [name.strip() for name in UNBOUND.strip().splitlines()]

# These act whatever the player holds, wears or rides.
ALWAYS = set("""
    gui.xaero_pac_key_open_menu iris.keybind.shaderPackSelection iris.keybind.toggleShaders
    justzoom.keybinds.keybind.zoom key.advancements key.aether.open_accessories.desc key.attack key.back key.chat
    key.command key.dragon_change_view key.drop key.fbxskins.menu key.fbxskins.open key.forward
    key.ftbultimine.default.ftbultimine key.fullscreen key.goety.dismiss key.hotbar.1 key.hotbar.2 key.hotbar.3
    key.hotbar.4 key.hotbar.5 key.hotbar.6 key.hotbar.7 key.hotbar.8 key.hotbar.9 key.inventory
    key.irons_spellbooks.spellbook_cast key.jade.config key.jade.narrate key.jade.show_overlay key.jade.show_recipes
    key.jade.show_uses key.jade.toggle_liquid key.journeymap.fullscreen_waypoints key.journeymap.map_toggle_alt
    key.journeymap.minimap_toggle_alt key.journeymap.minimap_type key.journeymap.zoom_in key.journeymap.zoom_out
    key.left key.mute_microphone key.nourished.openDietScreen key.pickItem key.pingwheel.ping_location key.playerlist
    key.puffish_skills.open key.push_to_talk key.quickActions key.right key.screenshot
    key.sophisticatedbackpacks.open_backpack key.swapOffhand key.tacz.crawl.desc key.toggleGui key.togglePerspective
    key.unmountVehicle key.use key.voice_chat key.voicespells.quick_recast placebo.toggleTrails placebo.toggleWings
    quark.keybind.camera_mode
""".split())

# An always-active key may share with these: a minigame, a camera or a menu takes the input over, or the pair is harmless.
SHARED_ON_PURPOSE = (
    "key.analogleverdrag.", "key.securitycraft.camera", "key.craftingtweaks.", "key.inventoryessentials.",
    "key.refinedstorage.focus", "simulated.keyinfo.", "key.ponder.", "key.the_bumblezone.beehemoth", "key.debug.",
    "key.spectator", "key.lrtactical.", "key.immersive_aircraft.mouse_control", "key.wands.wand_menu",
    # C crawls on foot; these need a mount or vehicle.
    "key.immersive_aircraft.boost", "key.dragon_strike", "key.jeg.vehicle_free_look",
)

# Tooltip, documentation, tool, reload, cast, talk and dismount keys that must never be unbound.
ESSENTIAL = """
    key.push_to_talk key.voice_chat key.mekanism.details key.mekanism.description key.mekanism.module_tweaker
    key.jade.show_details key.nourished.showTooltipDetails key.modularrouters.moduleInfo key.guideme.guide
    key.modonomicon.open_associated_entry key.ars_nouveau.open_documentation create.keyinfo.shift_modifier
    create.keyinfo.ctrl_modifier create.keyinfo.alt_modifier key.immersive_aircraft.dismount key.jeg.vehicle_dismount
    key.jeg.vehicle_brake_descend key.ntgl.leave key.buildinggadgets2.settings_menu key.buildinggadgets2.undo
    key.buildinggadgets2.anchor key.buildinggadgets2.range key.wands.wand_menu key.wands.wand_mode
    key.wands.wand_action key.wands.wand_undo key.wands.palette_menu key.effortlessbuilding.open_radial_menu
    key.effortlessbuilding.open_modifiers_screen key.effortlessbuilding.undo.desc key.effortlessbuilding.redo.desc
    keyinfo.copycats.fill_copycat railways.keyinfo.bogey_menu railways.keyinfo.cycle_menu
    createcasing.keyinfo.material_selector framedblocks.key.unlock_state_cycle key.tacz.reload.desc key.jeg.reload
    key.ntgl.reload key.pointblack.reload key.irons_spellbooks.spellbook_cast key.ars_nouveau.open_book
""".split()

# Held as modifiers or to jump: sharing them is intended.
HELD = {PREFIX + key for key in ("space", "left.shift", "left.control", "left.alt", "right.alt")}


def layout() -> dict:
    """The pack's keys as options.txt values."""
    out = {name: PREFIX + key for name, key in BINDS.items()}
    out.update((name, U) for name in UNBOUND)
    return out


def registered() -> dict:
    return json.loads(REGISTERED.read_text(encoding="utf-8"))


def parse(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        if line.startswith("key_") and ":" in line:
            name, value = line[4:].split(":", 1)
            out[name] = value
    return out


def problems(binds: dict, gui=frozenset()) -> list:
    """What breaks the rules at the top of this file, for a complete set of keys."""
    found, by_key = [], {}
    for name, value in binds.items():
        if value in (U, PREFIX + "-1") or value.startswith("key.mouse") or value in HELD or name in gui:
            continue
        by_key.setdefault(value, []).append(name)
    for value, names in sorted(by_key.items()):
        always = [n for n in names if n in ALWAYS]
        others = [n for n in names if n not in ALWAYS and not n.startswith(SHARED_ON_PURPOSE)]
        if len(always) > 1 or (always and others):
            found.append(f"CONFLICT {value}: {' '.join(always + others)}")
        key, _, modifier = value.partition(":")
        if modifier in ("CONTROL", "SHIFT"):
            blocked = [n for n in by_key.get(key, []) if n in ALWAYS]
            if blocked:
                found.append(f"BLOCKS {value} ({' '.join(names)}) stops {' '.join(blocked)} during sprint or sneak")
    found += [f"UNBOUND_ESSENTIAL {name}" for name in ESSENTIAL if binds.get(name) == U]
    return found


def check_layout() -> list:
    """The rules on every key of the client, and the generated files."""
    known, ours = registered(), layout()
    found = [f"UNKNOWN {name}: no mod registers it" for name in ours if name not in known]
    found += [f"TWICE {name}: in BINDS and in UNBOUND" for name in UNBOUND if name in BINDS]
    found += problems({name: ours.get(name, default) for name, (default, _) in known.items()},
                      {name for name, (_, where) in known.items() if where == "gui"})
    if not DEFAULTS.is_file() or parse(DEFAULTS.read_text(encoding="utf-8")) != ours:
        found.append(f"STALE {DEFAULTS.name}: run `python scripts/keybinds.py write`")
    return found


def untouched(binds: dict, released: dict) -> bool:
    """True when every key has the value that one release gave it: this player never changed a key.

    A value from another release counts as a change. The player may have picked it, and keeping a key too many is better
    than overwriting one. Only keys of mods that joined later may have the value of a later release."""
    keys = released["keys"]
    mine = {name: value for name, value in binds.items() if name in keys}
    if not mine:
        return False

    def fits(name, value, release):
        entry = keys[name]
        for pack in entry["pack"][release:] if entry.get("late") else entry["pack"][release:release + 1]:
            if value == pack or (pack is None and value in entry["mod"]):
                return True
        return False

    return any(all(fits(name, value, release) for name, value in mine.items())
               for release in range(len(released["releases"])))


def migrate(text: str, new: dict, released: dict) -> str:
    """options.txt with the new layout, or unchanged when the player changed any key. Other lines stay as they are."""
    if not untouched(parse(text), released):
        return text
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        name = body[4:].split(":", 1)[0]
        if body.startswith("key_") and ":" in body and name in new:
            lines[i] = f"key_{name}:{new[name]}{line[len(body):]}"
    return "".join(lines)


def write_json_lines(path: Path, head: str, entries: dict, tail: str) -> None:
    rows = ",\n".join(f"{json.dumps(name)}: {json.dumps(entries[name])}" for name in sorted(entries))
    path.write_text(head + rows + tail, encoding="utf-8", newline="\n")


def write_released(released: dict) -> None:
    write_json_lines(RELEASED, '{"releases": ' + json.dumps(released["releases"]) + ',\n"keys": {\n', released["keys"], "\n}}\n")


def snapshot(path: Path) -> int:
    old, new = registered(), parse(path.read_text(encoding="utf-8"))
    write_json_lines(REGISTERED, "{\n", {n: [v, old.get(n, ["", "world"])[1]] for n, v in new.items()}, "\n}\n")
    released = json.loads(RELEASED.read_text(encoding="utf-8"))
    for name, value in new.items():
        entry = released["keys"].setdefault(
            name, {"mod": [], "pack": [None] * len(released["releases"]), "late": True})
        if value not in entry["mod"]:
            entry["mod"].append(value)
    write_released(released)
    print(f"{len(new)} keys; new: {' '.join(sorted(set(new) - set(old))) or 'none'}")
    return 0


def release(tag: str) -> int:
    released, ours = json.loads(RELEASED.read_text(encoding="utf-8")), layout()
    if tag in released["releases"]:
        raise SystemExit(f"{tag} is already in {RELEASED.name}")
    for name in ours:
        released["keys"].setdefault(name, {"mod": [], "pack": [None] * len(released["releases"]), "late": True})
    released["releases"].append(tag)
    for name, entry in released["keys"].items():
        entry["pack"].append(ours.get(name))
    write_released(released)
    print(f"remembered the layout of {tag}")
    return 0


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "write":
        DEFAULTS.write_text("".join(f"key_{n}:{v}\n" for n, v in layout().items()), encoding="utf-8", newline="\n")
        print(f"wrote {len(BINDS)} keys and {len(UNBOUND)} unbound keys to {DEFAULTS}")
        return 0
    if cmd == "check":
        if len(sys.argv) > 2:
            gui = {name for name, (_, where) in registered().items() if where == "gui"}
            found = problems(parse(Path(sys.argv[2]).read_text(encoding="utf-8")), gui)
        else:
            found = check_layout()
        print("\n".join([*found, f"keybind problems: {len(found)}"]))
        return 1 if found else 0
    if len(sys.argv) != 3 or cmd not in ("apply", "snapshot", "release"):
        raise SystemExit(__doc__)
    if cmd == "release":
        return release(sys.argv[2])
    path = Path(sys.argv[2])
    if cmd == "snapshot":
        return snapshot(path)
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    new = migrate(text, layout(), json.loads(RELEASED.read_text(encoding="utf-8")))
    if new == text:
        print("nothing changed: this player's keys are their own, or already up to date")
        return 0
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    os.replace(tmp, path)
    print(f"moved {path} to the new keys")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
