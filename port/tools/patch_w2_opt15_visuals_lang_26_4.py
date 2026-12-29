#!/usr/bin/env python3
"""Deterministic, idempotent Wave-2 OPT-15 visuals, tooltips, JEI & lang patcher (MC 26.4).

Eliminates remaining verified tooltip crash risks, broken JEI visuals, missing
in-world block/item textures, raw untranslated `item.*`/`block.*`/`entity.*`/
`tooltip.*`/`gui.*` keys, and broken Italian (`it_it.json`) format-specifier
tooltips across 34 mod JARs without colliding with any Wave-1 or Wave-2 slice.

Targets (34 JARs, strictly composable atop Wave-1 and Wave-2 JARs):
  1. Tooltip Crash & Null-Safety Hardening (3 bytecode classes):
     - `Aether-Suite-26.4.jar` -> `com/aetherteam/aether/client/AetherClient`:
       guards `lambda$registerTooltipOverrides$0/1/2` reads of
       `AetherConfig.SERVER.{healing_gummy_swets,maximum_life_shards}` with
       `AetherConfig.SERVER_SPEC.isLoaded() ? get() : getDefault()`, preventing
       `IllegalStateException` before server config sync (`SessionSearchTrees`/JEI).
     - `TwilightForest-Suite-26.4.jar` -> `twilightforest/client/renderer/tooltip/PotionFlaskTooltipComponent`:
       guards `getPotionTooltips()` against `Minecraft.getInstance().level == null`
       by falling back to `20.0f` tick rate when `level` is null.
     - `Sophisticated-Suite-26.4.jar` -> `net/p3pp3rf1y/sophisticatedcore/client/ClientEventHandler`:
       guards `getStashTooltip(...)` against `Minecraft.getInstance().level == null`
       by returning `Optional.empty()`.
  2. Broken JEI Visuals (3 bytecode classes + 1 crisp generated PNG):
     - `JEI-Suite-26.4.jar` -> `com/christofmeg/justenoughbreeding/jei/JEIUtils.drawMobSlot`:
       repoints removed `textures/jei/atlas/gui/output_slot.png` to actual MC 26.4
       JEI sprite `textures/gui/sprites/output_slot.png` (`26x26`).
     - `Titanium-Suite-26.4.jar` -> `LaserDrillFluidCategory.draw` & `LaserDrillOreCategory.draw`:
       repoints nonexistent `neoforge:textures/gui/icons.png` (purple-black checkerboard
       over the biome-blacklist tree icon) to `industrialforegoing:textures/gui/jei_blacklist_icons.png`
       (`256x256` RGBA PNG with a crisp red cross at `(0, 16, 16x16)`).
  3. Missing In-World Block/Item Textures (4 JARs, 88 models):
     - `Supplementaries-Suite-26.4.jar`: updates 84 `suppsquared` ceiling candle
       holder models (`assets/suppsquared/models/block/candle_holders/*_ceiling_*.json`)
       from removed `block/chain` / `minecraft:block/chain` to MC 26.4 `minecraft:block/iron_chain`.
     - `Create-Suite-26.4.jar`: adds transparent `16x16`
       `assets/create_hypertube/textures/block/empty.png` referenced by
       `hypertube_junction` (`tube_junction{,_open}.json`).
     - `Titanium-Suite-26.4.jar`: copies `64x64`
       `assets/industrialforegoing/textures/item/infinity_backpack.png` to missing
       `assets/industrialforegoing/textures/block/infinity_backpack.png` referenced
       by `infinity_backpack_block.json`.
     - `lootr-neoforge-26.4-1.26.43.126.jar`: copies `64x64`
       `assets/lootr/textures/entity/chest/normal.png` to missing
       `assets/lootr/textures/block/trophy_chest.png` and generates `64x64` golden
       trophy texture `assets/lootr/textures/block/trophy_steve.png` for `trophy.json`.
  4. Raw Missing `en_us.json` Keys (20 JARs, 27 lang files, 67 verified keys):
     - 12 bytecode-literal keys, 24 registered item/block keys, and 31 visible
       registered entity keys (boats, rafts, mobs, companions).
  5. Broken Italian `it_it.json` Format-Specifier Tooltips (15 JARs, 40 keys):
     - Restores exact placeholder parity (`%s`, `%d`, `%1$s`, `%2$s`, `%3$s`, `%%`)
       and removes stale extraneous placeholders so Italian tooltips render cleanly
       without broken `$s` literals or missing numbers.

Safety invariants:
  - OW2 ASM 9.x `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`
    or `EXPAND_FRAMES`).
  - Explicit `Opcodes.F_FULL` `FrameNode`s on all inserted branch targets.
  - `CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` check + `max_major <= 69`.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips `.SF/.RSA/.DSA/.EC`.
  - Deterministic timestamps, UTF-8 no BOM, idempotent `--check` (read-only) and `--apply` (atomic).

Usage:
  python port/tools/patch_w2_opt15_visuals_lang_26_4.py --check <jar_or_mods_dir>...
  python port/tools/patch_w2_opt15_visuals_lang_26_4.py --apply <jar_or_mods_dir>...

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

FIXED_DOS_TIME = (2026, 1, 1, 0, 0, 0)

# Bytecode-patched JARs (6 classes across 5 JARs)
AETHER_JAR = "Aether-Suite-26.4.jar"
TWILIGHT_JAR = "TwilightForest-Suite-26.4.jar"
SOPHISTICATED_JAR = "Sophisticated-Suite-26.4.jar"
JEI_JAR = "JEI-Suite-26.4.jar"
TITANIUM_JAR = "Titanium-Suite-26.4.jar"

# Texture/model-patched JARs
SUPP_JAR = "Supplementaries-Suite-26.4.jar"
CREATE_JAR = "Create-Suite-26.4.jar"
LOOTR_JAR = "lootr-neoforge-26.4-1.26.43.126.jar"

# Verified missing en_us.json additions: jar -> entry_path -> {key: value}
EN_US_ADDITIONS: dict[str, dict[str, dict[str, str]]] = {
    "AE2-Suite-26.4.jar": {
        "assets/extendedae_plus/lang/en_us.json": {
            "item.extendedae_plus.entity_speed_card.x1": "Entity Speed Card (x1)",
        },
        "assets/wcwt/lang/en_us.json": {
            "gui.useless_mod.omniversal_pattern.too_many_slots": "Too many recipe slots to encode",
        },
        "assets/ae2lt/lang/en_us.json": {
            "item.ae2lt.phase_lock_projection_head": "Phase-Lock Projection Helmet",
            "item.ae2lt.phase_lock_projection_legs": "Phase-Lock Projection Leggings",
            "item.ae2lt.phase_lock_projection_feet": "Phase-Lock Projection Boots",
        },
    },
    "Aether-Suite-26.4.jar": {
        "assets/deep_aether/lang/en_us.json": {
            "block.deep_aether.cruderoot_log_wall": "Cruderoot Log Wall",
            "item.deep_aether.magnetic_cog": "Magnetic Cog",
            "item.deep_aether.magnetic_staff": "Magnetic Staff",
            "item.deep_aether.mimic_eye": "Mimic Eye",
            "item.deep_aether.sentry_alarm": "Sentry Alarm",
        },
    },
    "ArsNouveau-Suite-26.4.jar": {
        "assets/ars_nouveau/lang/en_us.json": {
            "entity.ars_nouveau.archwood_boat": "Archwood Boat",
        },
    },
    "Balm-Suite-26.4.jar": {
        "assets/farmingforblockheads/lang/en_us.json": {
            "entity.farmingforblockheads.courier": "Courier",
        },
    },
    "Cataclysm-Suite-26.4.jar": {
        "assets/cataclysm/lang/en_us.json": {
            "item.cataclysm.ignitium_upgrade.base_slot.desc": "Add Netherite Armor, Weapon, or Tool",
            "item.cataclysm.ignitium_upgrade.additions_slot.desc": "Add Ignitium Ingot",
            "entity.cataclysm.accretion_ride": "Press Sneak to dismount",
            "item.cataclysm.belt_of_monstrosity": "Belt of Monstrosity",
            "item.cataclysm.blazing_bone": "Blazing Bone",
            "item.cataclysm.blood_clot": "Blood Clot",
            "item.cataclysm.cursium_upgrade_smithing_template": "Smithing Template",
            "item.cataclysm.urchin_spike": "Urchin Spike",
            "entity.cataclysm.brontes": "Brontes",
            "entity.cataclysm.cursed_sandstorm": "Cursed Sandstorm",
        },
    },
    "deeperdarker-neoforge-26.4-1.4.1.jar": {
        "assets/deeperdarker/lang/en_us.json": {
            "entity.deeperdarker.bloom_boat": "Bloom Boat",
            "entity.deeperdarker.bloom_chest_boat": "Bloom Boat with Chest",
            "entity.deeperdarker.echo_boat": "Echo Boat",
            "entity.deeperdarker.echo_chest_boat": "Echo Boat with Chest",
        },
    },
    "eternalstarlight-26.4.jar": {
        "assets/eternal_starlight/lang/en_us.json": {
            "entity.eternal_starlight.solar_creeper": "Solar Creeper",
        },
    },
    "FarmersDelight-Suite-26.4.jar": {
        "assets/delightful/lang/en_us.json": {
            "tooltip.forgotten_sword": "Deals 1.5x damage to non-boss Undergarden mobs.",
            "tooltip.froststeel_sword": "Slows targets.",
            "tooltip.utheric_sword": "Deals 1.5x damage to Rotspawn.",
        },
        "assets/farmersdelight/lang/en_us.json": {
            "item.farmersdelight.copper_knife": "Copper Knife",
        },
        "assets/dungeonsdelight/lang/en_us.json": {
            "entity.dungeonsdelight.wormwood_boat": "Wormwood Boat",
            "entity.dungeonsdelight.wormwood_chest_boat": "Wormwood Boat with Chest",
        },
        "assets/expandeddelight/lang/en_us.json": {
            "entity.expandeddelight.cinnamon_boat": "Cinnamon Boat",
            "entity.expandeddelight.cinnamon_chest_boat": "Cinnamon Boat with Chest",
        },
        "assets/culturaldelights/lang/en_us.json": {
            "entity.culturaldelights.beanstalk_raft": "Beanstalk Raft",
            "entity.culturaldelights.beanstalk_chest_raft": "Beanstalk Raft with Chest",
        },
    },
    "ForbiddenArcanus-Suite-26.4.jar": {
        "assets/forbidden_arcanus/lang/en_us.json": {
            "tooltip.forbidden_arcanus.aureal_tank.tier": "Tier %s",
            "block.forbidden_arcanus.desk": "Desk",
            "block.forbidden_arcanus.wand_desk": "Wand Desk",
            "entity.forbidden_arcanus.aurum_boat": "Aurum Boat",
            "entity.forbidden_arcanus.aurum_chest_boat": "Aurum Boat with Chest",
            "entity.forbidden_arcanus.edelwood_boat": "Edelwood Boat",
            "entity.forbidden_arcanus.edelwood_chest_boat": "Edelwood Boat with Chest",
        },
    },
    "goety-3.2.3.jar": {
        "assets/goety/lang/en_us.json": {
            "item.goety.bone_shard": "Bone Shard",
            "item.goety.cooking_ladle": "Cooking Ladle",
        },
    },
    "hexerei-26.4.jar": {
        "assets/hexerei/lang/en_us.json": {
            "item.hexerei.broom_keychain_base": "Broom Keychain Base",
            "item.hexerei.crow_blank_amulet_trinket": "Blank Crow Amulet Trinket",
            "item.hexerei.crow_blank_amulet_trinket_frame": "Blank Crow Amulet Trinket Frame",
        },
    },
    "ImmersiveEngineering-Suite-26.4.jar": {
        "assets/immersiveengineering/lang/en_us.json": {
            "item.immersiveengineering.toolbox.name": "Engineer's Toolbox",
        },
    },
    "IronsSpellbooks-Suite-26.4.jar": {
        "assets/irons_lib/lang/en_us.json": {
            "block.irons_lib.inscription_table": "Transmog Table",
        },
        "assets/irons_spellbooks/lang/en_us.json": {
            "item.irons_spellbooks.legendary_spell_book": "Legendary Spell Book",
            "item.irons_spellbooks.wizard_hat": "Wizard Hat",
            "entity.irons_spellbooks.scapegoat": "Scapegoat",
        },
    },
    "jegn-1.8.5+neoforge26.4.jar": {
        "assets/jeg/lang/en_us.json": {
            "item.jeg.gunsmith_manual": "Gunsmith Manual",
            "item.jeg.gunsmith_manual.info": "Right-click to learn gunsmithing recipes",
            "item.jeg.gunsmith_manual.learned": "Learned gunsmithing recipes!",
        },
    },
    "Malum-Suite-26.4.jar": {
        "assets/malum/lang/en_us.json": {
            "entity.malum.runewood_boat": "Runewood Boat",
            "entity.malum.runewood_chest_boat": "Runewood Boat with Chest",
            "entity.malum.soulwood_boat": "Soulwood Boat",
            "entity.malum.soulwood_chest_boat": "Soulwood Boat with Chest",
        },
    },
    "Nourished-Suite-26.4.jar": {
        "assets/nourished/lang/en_us.json": {
            "item.nourished.nourished_book": "Nourished Guide",
        },
    },
    "Occultism-Suite-26.4.jar": {
        "assets/occultism/lang/en_us.json": {
            "entity.occultism.drikwing": "Drikwing",
            "entity.occultism.wingnis": "Wingnis",
        },
    },
    "oritech-2.0.0-exp18.jar": {
        "assets/oritech/lang/en_us.json": {
            "tooltip.oritech.schrodingers_safe.sources": "Applicable energy sources:",
        },
    },
    "Storage-Addons-Suite-26.4.jar": {
        "assets/storagedrawers/lang/en_us.json": {
            "tooltip.storagedrawers.waila.balanced": "Balanced",
        },
    },
    "Tinkers-Suite-26.4.jar": {
        "assets/tconstruct/lang/en_us.json": {
            "entity.tconstruct.fancy_item_frame": "Fancy Item Frame",
        },
    },
}

# Verified broken Italian format-specifier fixes (40 keys across 15 JARs)
IT_IT_FIXES: dict[str, dict[str, dict[str, str]]] = {
    "AE2-Suite-26.4.jar": {
        "assets/ae2/lang/it_it.json": {
            "gui.ae2.NetworkDetails": "Dettagli della rete (%d canali)",
            "gui.ae2.StoredSize": "Dimensione archiviata: %dx%dx%d",
            "waila.ae2.Contains": "Contiene: %s",
            "waila.ae2.Crafting": "Fabbricazione: %s",
        },
    },
    "ArsNouveau-Suite-26.4.jar": {
        "assets/ars_nouveau/lang/it_it.json": {
            "ars_nouveau.color_gui.blue_slider": "Blu: %s",
            "ars_nouveau.color_gui.green_slider": "Verde: %s",
            "ars_nouveau.color_gui.red_slider": "Rosso: %s",
            "ars_nouveau.sounds.pitch": "Tono: %s",
            "ars_nouveau.sounds.volume": "Volume: %s",
            "ars_nouveau.storage.inv_too_far": "L'inventario deve trovarsi entro %s blocchi.",
            "ars_nouveau.storage.lectern_too_far": "Il leggio deve trovarsi entro %s blocchi.",
        },
    },
    "Balm-Suite-26.4.jar": {
        "assets/waystones/lang/it_it.json": {
            "container.waystones.waystone_settings": "Modifica %s",
        },
    },
    "Cataclysm-Suite-26.4.jar": {
        "assets/cataclysm/lang/it_it.json": {
            "item.cataclysm.sandstorm_in_a_bottle.desc": "Clic destro per evocare 2 tempeste di sabbia orbitanti",
        },
    },
    "Curios-Suite-26.4.jar": {
        "assets/artifacts/lang/it_it.json": {
            "artifacts.tooltip.ability.retaliation_effects.fire.chance": "Ha una probabilità del %s%% di incendiare gli attaccanti",
            "artifacts.tooltip.ability.retaliation_effects.lightning.chance": "Ha una probabilità del %s%% di folgorare gli attaccanti",
            "artifacts.tooltip.ability.retaliation_effects.thorns.chance": "Ha una probabilità del %s%% di danneggiare gli attaccanti",
        },
    },
    "ImmersiveEngineering-Suite-26.4.jar": {
        "assets/immersiveengineering/lang/it_it.json": {
            "desc.immersiveengineering.info.durability": "Durabilità:",
            "ie.manual.entry.minerals_desc": "%1$s\nÈ composto da: %2$s\n\nI suoi depositi sono:%3$s",
        },
    },
    "IronsSpellbooks-Suite-26.4.jar": {
        "assets/irons_spellbooks/lang/it_it.json": {
            "item.irons_spellbooks.wayward_compass.error": "Nessuna catacomba caricata. [%s] per cercare",
            "death.attack.blood_magic": "%1$s è stato ucciso dalla magia del sangue di %2$s",
            "commands.irons_spellbooks.create_spell.failed_max_level": "Creazione fallita. Il livello massimo di %s è %d",
        },
    },
    "journeymap-neoforge-26.4-6.0.12.jar": {
        "assets/journeymap/lang/it_it.json": {
            "jm.waypoint.group.edit.id": "Id: %s",
            "jm.waypoint.group.edit.waypoints": "Punti di interesse: %s",
        },
    },
    "LetsDo-Suite-26.4.jar": {
        "assets/beachparty/lang/it_it.json": {
            "tooltip.beachparty.effect.item.beachparty.beach_hat": "Riduce i danni da fuoco del %s%%",
            "tooltip.beachparty.effect.item.beachparty.bikini": "Aumenta la velocità di nuoto del %s%%",
            "tooltip.beachparty.effect.item.beachparty.rubber_ring_axolotl": "Aumenta la velocità di nuoto del %s%%, impedisce l'immersione",
            "tooltip.beachparty.effect.item.beachparty.rubber_ring_blue": "Aumenta la velocità di nuoto del %s%%, impedisce l'immersione",
            "tooltip.beachparty.effect.item.beachparty.rubber_ring_pelican": "Aumenta la velocità di nuoto del %s%%, impedisce l'immersione",
            "tooltip.beachparty.effect.item.beachparty.rubber_ring_pink": "Aumenta la velocità di nuoto del %s%%, impedisce l'immersione",
            "tooltip.beachparty.effect.item.beachparty.rubber_ring_stripped": "Aumenta la velocità di nuoto del %s%%, impedisce l'immersione",
            "tooltip.beachparty.effect.item.beachparty.sunglasses": "Riduce i danni da fuoco del %s%%",
            "tooltip.beachparty.effect.item.beachparty.swim_wings": "Riduce i danni da caduta del %s%%",
            "tooltip.beachparty.effect.item.beachparty.trunks": "Aumenta la velocità di nuoto del %s%%",
        },
    },
    "Mekanism-Suite-26.4.jar": {
        "assets/mekanismgenerators/lang/it_it.json": {
            "turbine.mekanismgenerators.flow_rate": "Flusso: %1$s mB/t (%2$s%%)",
        },
    },
    "Occultism-Suite-26.4.jar": {
        "assets/occultism/lang/it_it.json": {
            "item.occultism.magic_lamp_empty.tooltip_filled": "%s dimora in questa lampada.",
        },
    },
    "oritech-2.0.0-exp18.jar": {
        "assets/oritech/lang/it_it.json": {
            "tooltip.oritech.energy_stored": "Immagazzinati: %d/%d RF",
        },
    },
    "productivebees-26.4-13.13.0.jar": {
        "assets/productivebees/lang/it_it.json": {
            "productivebees.information.attribute.health": "Salute: %s/%s",
        },
    },
    "StorageNetwork-Suite-26.4.jar": {
        "assets/storagenetwork/lang/it_it.json": {
            "gui.storagenetwork.operate.tooltip": "Se il controllo logico ha successo, il cavo opera",
        },
    },
    "SuperMartijn642-Suite-26.4.jar": {
        "assets/itemcollectors/lang/it_it.json": {
            "itemcollectors.basic_collector.info": "Può raccogliere oggetti in un'area attorno a sé",
            "itemcollectors.advanced_collector.info": "Può raccogliere oggetti in un'area attorno a sé, gli oggetti possono essere filtrati",
        },
    },
}

BYTECODE_JARS = (AETHER_JAR, TWILIGHT_JAR, SOPHISTICATED_JAR, JEI_JAR, TITANIUM_JAR)
ASSET_ONLY_JARS = (CREATE_JAR, LOOTR_JAR, SUPP_JAR)

ALL_JARS: tuple[str, ...] = tuple(
    sorted(
        set(BYTECODE_JARS)
        | set(ASSET_ONLY_JARS)
        | set(EN_US_ADDITIONS.keys())
        | set(IT_IT_FIXES.keys())
    )
)


def _make_png(width: int, height: int, rgba_rows: list[bytes]) -> bytes:
    """Encode an uncompressed/zlib RGBA PNG deterministically (no external deps)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    for row in rgba_rows:
        raw.append(0)  # filter type 0 (None)
        raw.extend(row)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    compressed = zlib.compress(bytes(raw), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )


def build_transparent_16x16_png() -> bytes:
    row = b"\x00\x00\x00\x00" * 16
    return _make_png(16, 16, [row] * 16)


def build_jei_blacklist_icons_png() -> bytes:
    """Build deterministic 256x256 RGBA atlas with a crisp red-cross icon at (0, 16, 16x16)."""
    # Drawn at UV (0, 16) size 16x16 over the biome blacklist tree icon in Industrial Foregoing JEI.
    empty_row = b"\x00\x00\x00\x00" * 256
    rows = [empty_row] * 256
    for y in range(16):
        line = bytearray(256 * 4)
        for x in range(16):
            # Clean diagonal red X with dark outline inside 16x16 tile (padding 2px)
            if 2 <= x <= 13 and 2 <= y <= 13:
                d1 = abs(x - y)
                d2 = abs(x - (15 - y))
                d = min(d1, d2)
                off = x * 4
                if d <= 1:
                    # Bright crimson red cross with slight top highlight
                    r = 235 if y < 8 else 210
                    g = 45 if y < 8 else 32
                    b = 45 if y < 8 else 32
                    line[off : off + 4] = bytes((r, g, b, 240))
                elif d == 2:
                    # Crisp dark outline for readability on light/dark JEI themes
                    line[off : off + 4] = bytes((65, 12, 12, 220))
        rows[16 + y] = bytes(line)
    return _make_png(256, 256, rows)


def build_lootr_trophy_steve_png() -> bytes:
    """Build deterministic 64x64 golden statue skin texture for lootr:block/trophy_steve."""
    rows: list[bytes] = []
    for y in range(64):
        line = bytearray(64 * 4)
        for x in range(64):
            # Subtle brushed gold gradient matching trophy pedestal & golden statue aesthetic
            shade = ((x * 7 + y * 13) % 19) - 9
            r = max(0, min(255, 224 + shade))
            g = max(0, min(255, 182 + shade))
            b = max(0, min(255, 58 + shade // 2))
            a = 255
            # Subtle eye accents on head front region (8..15, 8..15) so statue face reads cleanly
            if 11 <= y <= 12 and ((9 <= x <= 10) or (13 <= x <= 14)):
                r, g, b = 122, 86, 22
            off = x * 4
            line[off : off + 4] = bytes((r, g, b, a))
        rows.append(bytes(line))
    return _make_png(64, 64, rows)


JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchW2Opt15 {
    private static final int MAX_CLASS_MAJOR = 69;

    // 1. Aether-Suite: guard AetherConfig.SERVER.{healing_gummy_swets,maximum_life_shards}.get()
    private static final String AETHER_CLIENT = "com/aetherteam/aether/client/AetherClient.class";
    private static final String AETHER_CONFIG = "com/aetherteam/aether/AetherConfig";
    private static final String AETHER_HELPER = "oalgo$opt15GetServerValue";
    private static final String AETHER_HELPER_DESC =
        "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;";
    private static final String CONFIG_VALUE_OWNER = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";

    // 2. TwilightForest-Suite: guard Minecraft.getInstance().level == null in PotionFlaskTooltipComponent
    private static final String TF_POTION_FLASK = "twilightforest/client/renderer/tooltip/PotionFlaskTooltipComponent.class";
    private static final String TF_HELPER = "oalgo$opt15ClientTickRate";
    private static final String TF_HELPER_DESC = "()F";

    // 3. Sophisticated-Suite: guard Minecraft.getInstance().level == null in ClientEventHandler.getStashTooltip
    private static final String SOPH_CLIENT_EVENTS = "net/p3pp3rf1y/sophisticatedcore/client/ClientEventHandler.class";
    private static final String SOPH_MARKER = "oalgo$opt15StashNullLevelGuard";

    // 4. JEI-Suite: fix removed output_slot texture path in JustEnoughBreeding JEIUtils.drawMobSlot
    private static final String JEB_UTILS = "com/christofmeg/justenoughbreeding/jei/JEIUtils.class";
    private static final String OLD_JEB_SLOT = "textures/jei/atlas/gui/output_slot.png";
    private static final String NEW_JEB_SLOT = "textures/gui/sprites/output_slot.png";

    // 5. Titanium-Suite: repoint nonexistent neoforge:textures/gui/icons.png in LaserDrill JEI categories
    private static final String IF_LASER_FLUID = "com/buuz135/industrial/plugin/jei/category/LaserDrillFluidCategory.class";
    private static final String IF_LASER_ORE = "com/buuz135/industrial/plugin/jei/category/LaserDrillOreCategory.class";
    private static final String NEW_IF_NS = "industrialforegoing";
    private static final String NEW_IF_ICONS = "textures/gui/jei_blacklist_icons.png";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchW2Opt15 <check|apply> <jarPath>...");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            boolean pending = processJar(jarPath, apply);
            if (pending) anyPending = true;
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJar(Path jarPath, boolean apply) throws Exception {
        String name = jarPath.getFileName().toString();
        Set<String> targets = switch (name) {
            case "Aether-Suite-26.4.jar" -> Set.of(AETHER_CLIENT);
            case "TwilightForest-Suite-26.4.jar" -> Set.of(TF_POTION_FLASK);
            case "Sophisticated-Suite-26.4.jar" -> Set.of(SOPH_CLIENT_EVENTS);
            case "JEI-Suite-26.4.jar" -> Set.of(JEB_UTILS);
            case "Titanium-Suite-26.4.jar" -> Set.of(IF_LASER_FLUID, IF_LASER_ORE);
            default -> Set.of();
        };
        if (targets.isEmpty()) return false;

        Map<String, byte[]> patchedEntries = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entryName : targets) {
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) {
                    throw new IllegalStateException("Missing target class " + entryName + " in " + name);
                }
                byte[] orig = zf.getInputStream(ze).readAllBytes();
                byte[] out = transformClass(name, entryName, orig);
                if (out != null) {
                    patchedEntries.put(entryName, out);
                }
            }
        }

        if (patchedEntries.isEmpty()) {
            System.out.println("[BYTECODE OK] " + name);
            return false;
        }
        if (!apply) {
            System.out.println("[BYTECODE PENDING] " + name + " (" + patchedEntries.size() + " classes)");
            return true;
        }

        rewriteJarAtomically(jarPath, patchedEntries);
        System.out.println("[BYTECODE PATCHED] " + name + " (" + patchedEntries.size() + " classes)");
        return true;
    }

    private static byte[] transformClass(String jarName, String entryName, byte[] orig) {
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean changed = switch (entryName) {
            case AETHER_CLIENT -> patchAetherClient(cn);
            case TF_POTION_FLASK -> patchTwilightPotionFlask(cn);
            case SOPH_CLIENT_EVENTS -> patchSophisticatedStashTooltip(cn);
            case JEB_UTILS -> patchJebOutputSlot(cn);
            case IF_LASER_FLUID, IF_LASER_ORE -> patchLaserDrillCategory(cn);
            default -> false;
        };
        if (!changed) return null;

        verifyDuplicateMembers(cn);
        int major = cn.version & 0xFFFF;
        if (major > MAX_CLASS_MAJOR) {
            throw new IllegalStateException("Class major " + major + " > " + MAX_CLASS_MAJOR + " in " + cn.name);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] result = cw.toByteArray();

        // Validate via CheckClassAdapter + BasicVerifier
        ClassReader checkCr = new ClassReader(result);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        checkCr.accept(cca, 0);
        ClassNode checkCn = new ClassNode();
        checkCr.accept(checkCn, 0);
        for (MethodNode mn : checkCn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(checkCn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + checkCn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return result;
    }

    private static void verifyDuplicateMembers(ClassNode cn) {
        Set<String> fKeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String k = fn.name + ":" + fn.desc;
            if (!fKeys.add(k)) throw new IllegalStateException("Duplicate field " + k + " in " + cn.name);
        }
        Set<String> mKeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String k = mn.name + mn.desc;
            if (!mKeys.add(k)) throw new IllegalStateException("Duplicate method " + k + " in " + cn.name);
        }
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    /**
     * AetherClient: redirect ConfigValue.get() in lambda$registerTooltipOverrides$0/1/2
     * through private static oalgo$opt15GetServerValue(ConfigValue) which checks
     * AetherConfig.SERVER_SPEC.isLoaded() ? cv.get() : cv.getDefault().
     */
    private static boolean patchAetherClient(ClassNode cn) {
        boolean already = hasMethod(cn, AETHER_HELPER, AETHER_HELPER_DESC);
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$registerTooltipOverrides$")) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && CONFIG_VALUE_OWNER.equals(mi.owner)
                    && "get".equals(mi.name)
                    && "()Ljava/lang/Object;".equals(mi.desc)) {
                    MethodInsnNode repl = new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, AETHER_HELPER, AETHER_HELPER_DESC, false);
                    mn.instructions.set(mi, repl);
                    insn = repl;
                    replaced++;
                }
            }
        }
        if (replaced == 0 && already) return false;
        if (replaced == 0) {
            throw new IllegalStateException("No ConfigValue.get() found in AetherClient.lambda$registerTooltipOverrides$*");
        }
        if (!already) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                AETHER_HELPER,
                AETHER_HELPER_DESC,
                null,
                null
            );
            LabelNode fallbackLabel = new LabelNode();
            InsnList il = helper.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AETHER_CONFIG, "SERVER_SPEC",
                "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, fallbackLabel));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONFIG_VALUE_OWNER, "get", "()Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(fallbackLabel);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CONFIG_VALUE_OWNER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONFIG_VALUE_OWNER, "getDefault", "()Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            helper.maxStack = 2;
            helper.maxLocals = 1;
            cn.methods.add(helper);
        }
        return true;
    }

    /**
     * PotionFlaskTooltipComponent.getPotionTooltips(): replace
     *   Minecraft.getInstance().level.tickRateManager().tickrate()
     * with static helper oalgo$opt15ClientTickRate() returning 20.0f if level == null.
     */
    private static boolean patchTwilightPotionFlask(ClassNode cn) {
        if (hasMethod(cn, TF_HELPER, TF_HELPER_DESC)) return false;
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("getPotionTooltips".equals(mn.name) && "()Ljava/util/List;".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing getPotionTooltips() in " + cn.name);
        }
        boolean found = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m1
                && m1.getOpcode() == Opcodes.INVOKESTATIC
                && "net/minecraft/client/Minecraft".equals(m1.owner)
                && "getInstance".equals(m1.name)) {
                AbstractInsnNode n2 = nextReal(m1.getNext());
                AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
                AbstractInsnNode n4 = n3 != null ? nextReal(n3.getNext()) : null;
                if (n2 instanceof FieldInsnNode f2 && f2.getOpcode() == Opcodes.GETFIELD
                    && "net/minecraft/client/Minecraft".equals(f2.owner) && "level".equals(f2.name)
                    && n3 instanceof MethodInsnNode m3 && "tickRateManager".equals(m3.name)
                    && n4 instanceof MethodInsnNode m4 && "tickrate".equals(m4.name)) {
                    MethodInsnNode call = new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, TF_HELPER, TF_HELPER_DESC, false);
                    target.instructions.insertBefore(m1, call);
                    target.instructions.remove(m1);
                    target.instructions.remove(n2);
                    target.instructions.remove(n3);
                    target.instructions.remove(n4);
                    found = true;
                    break;
                }
            }
        }
        if (!found) {
            throw new IllegalStateException("Expected Minecraft.getInstance().level.tickRateManager().tickrate() not found in " + cn.name);
        }
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            TF_HELPER,
            TF_HELPER_DESC,
            null,
            null
        );
        LabelNode nullLabel = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nullLabel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
            "tickRateManager", "()Lnet/minecraft/world/TickRateManager;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/TickRateManager",
            "tickrate", "()F", false));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(nullLabel);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{}));
        il.add(new LdcInsnNode(20.0f));
        il.add(new InsnNode(Opcodes.FRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 1;
        cn.methods.add(helper);
        return true;
    }

    /**
     * SophisticatedCore ClientEventHandler.getStashTooltip: return Optional.empty()
     * immediately if Minecraft.getInstance().level == null.
     */
    private static boolean patchSophisticatedStashTooltip(ClassNode cn) {
        if (hasField(cn, SOPH_MARKER)) return false;
        MethodNode target = null;
        String desc = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;Lnet/p3pp3rf1y/sophisticatedcore/api/IStashStorageItem;)Ljava/util/Optional;";
        for (MethodNode mn : cn.methods) {
            if ("getStashTooltip".equals(mn.name) && desc.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing getStashTooltip in " + cn.name);
        }
        LabelNode proceed = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        prefix.add(new JumpInsnNode(Opcodes.IFNONNULL, proceed));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty",
            "()Ljava/util/Optional;", false));
        prefix.add(new InsnNode(Opcodes.ARETURN));
        prefix.add(proceed);
        prefix.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{
                "net/minecraft/world/item/ItemStack",
                "net/minecraft/world/item/ItemStack",
                "net/p3pp3rf1y/sophisticatedcore/api/IStashStorageItem"
            },
            0,
            new Object[]{}
        ));
        target.instructions.insert(prefix);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            SOPH_MARKER, "Z", null, 1));
        return true;
    }

    /**
     * JustEnoughBreeding JEIUtils.drawMobSlot: fix removed output_slot.png path.
     */
    private static boolean patchJebOutputSlot(ClassNode cn) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            if (!"drawMobSlot".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && OLD_JEB_SLOT.equals(ldc.cst)) {
                    ldc.cst = NEW_JEB_SLOT;
                    changed++;
                }
            }
        }
        if (changed > 0) return true;
        // Verify already patched
        for (MethodNode mn : cn.methods) {
            if (!"drawMobSlot".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && NEW_JEB_SLOT.equals(ldc.cst)) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("Neither old nor new output_slot.png LDC found in " + cn.name);
    }

    /**
     * Industrial Foregoing LaserDrill{Fluid,Ore}Category.draw:
     * replace Identifier.fromNamespaceAndPath("neoforge", "textures/gui/icons.png")
     * with Identifier.fromNamespaceAndPath("industrialforegoing", "textures/gui/jei_blacklist_icons.png").
     */
    private static boolean patchLaserDrillCategory(ClassNode cn) {
        int changed = 0;
        boolean sawNew = false;
        for (MethodNode mn : cn.methods) {
            if (!"draw".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc1 && "neoforge".equals(ldc1.cst)) {
                    AbstractInsnNode n2 = nextReal(ldc1.getNext());
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
                    if (n2 instanceof LdcInsnNode ldc2 && "textures/gui/icons.png".equals(ldc2.cst)
                        && n3 instanceof MethodInsnNode mi
                        && "net/minecraft/resources/Identifier".equals(mi.owner)
                        && "fromNamespaceAndPath".equals(mi.name)) {
                        ldc1.cst = NEW_IF_NS;
                        ldc2.cst = NEW_IF_ICONS;
                        changed++;
                    }
                } else if (insn instanceof LdcInsnNode ldc && NEW_IF_ICONS.equals(ldc.cst)) {
                    sawNew = true;
                }
            }
        }
        if (changed > 0) return true;
        if (sawNew) return false;
        throw new IllegalStateException("Expected neoforge:textures/gui/icons.png not found in " + cn.name);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        while (insn != null && (insn instanceof LineNumberNode || insn instanceof LabelNode || insn instanceof FrameNode)) {
            insn = insn.getNext();
        }
        return insn;
    }

    private static void rewriteJarAtomically(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Path tmp = Files.createTempFile(jarPath.getParent(), ".opt15-bc-", ".jar");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                Set<String> written = new HashSet<>();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String enName = ze.getName();
                    if (isSignatureEntry(enName)) continue;
                    if (!written.add(enName)) continue;

                    byte[] data = replacements.containsKey(enName)
                        ? replacements.get(enName)
                        : zf.getInputStream(ze).readAllBytes();

                    ZipEntry out = new ZipEntry(enName);
                    out.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0, 0));
                    boolean store = ze.isDirectory()
                        || (enName.startsWith("META-INF/jarjar/") && enName.endsWith(".jar"))
                        || ze.getMethod() == ZipEntry.STORED;
                    if (store) {
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(out);
                    if (!ze.isDirectory()) {
                        zos.write(data);
                    }
                    zos.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String up = name.toUpperCase(Locale.ROOT);
        return up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC");
    }
}
"""


def _is_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    up = name.upper()
    return up.endswith(".SF") or up.endswith(".RSA") or up.endswith(".DSA") or up.endswith(".EC")


def _compute_resource_changes(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    """Compute all pending resource/lang/texture/model updates for a single JAR."""
    import zipfile

    jname = jar_path.name
    updates: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. Lang additions (en_us.json)
        for lang_path, additions in EN_US_ADDITIONS.get(jname, {}).items():
            if lang_path not in names:
                raise RuntimeError(f"Missing {lang_path} in {jname}")
            raw = zf.read(lang_path)
            if raw.startswith(b"\xef\xbb\xbf"):
                raw = raw[3:]
            data = json.loads(raw.decode("utf-8"))
            added = 0
            for k, v in additions.items():
                if k not in data:
                    data[k] = v
                    added += 1
            if added:
                updates[lang_path] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                notes.append(f"{lang_path} (+{added} en_us)")

        # 2. Italian format-specifier fixes (it_it.json)
        for lang_path, fixes in IT_IT_FIXES.get(jname, {}).items():
            if lang_path not in names:
                raise RuntimeError(f"Missing {lang_path} in {jname}")
            raw = zf.read(lang_path)
            if raw.startswith(b"\xef\xbb\xbf"):
                raw = raw[3:]
            data = json.loads(raw.decode("utf-8"))
            changed = 0
            for k, v in fixes.items():
                if data.get(k) != v:
                    data[k] = v
                    changed += 1
            if changed:
                updates[lang_path] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                notes.append(f"{lang_path} ({changed} it_it fmt)")

        # 3. Missing in-world block/item/JEI textures & model refs
        if jname == SUPP_JAR:
            chain_fixed = 0
            for n in sorted(names):
                if n.startswith("assets/suppsquared/models/block/candle_holders/") and n.endswith(".json"):
                    raw = zf.read(n)
                    txt = raw.decode("utf-8")
                    if '"block/chain"' in txt or '"minecraft:block/chain"' in txt:
                        new_txt = txt.replace('"minecraft:block/chain"', '"minecraft:block/iron_chain"')
                        new_txt = new_txt.replace('"block/chain"', '"minecraft:block/iron_chain"')
                        if new_txt != txt:
                            # Validate JSON syntax
                            json.loads(new_txt)
                            updates[n] = new_txt.encode("utf-8")
                            chain_fixed += 1
            if chain_fixed:
                notes.append(f"suppsquared candle_holders chain->iron_chain ({chain_fixed} models)")

        elif jname == CREATE_JAR:
            empty_path = "assets/create_hypertube/textures/block/empty.png"
            if empty_path not in names:
                updates[empty_path] = build_transparent_16x16_png()
                notes.append(f"+{empty_path}")

        elif jname == TITANIUM_JAR:
            jei_icon_path = "assets/industrialforegoing/textures/gui/jei_blacklist_icons.png"
            if jei_icon_path not in names:
                updates[jei_icon_path] = build_jei_blacklist_icons_png()
                notes.append(f"+{jei_icon_path}")
            bp_block_path = "assets/industrialforegoing/textures/block/infinity_backpack.png"
            bp_item_path = "assets/industrialforegoing/textures/item/infinity_backpack.png"
            if bp_block_path not in names:
                if bp_item_path not in names:
                    raise RuntimeError(f"Missing {bp_item_path} in {jname}")
                updates[bp_block_path] = zf.read(bp_item_path)
                notes.append(f"+{bp_block_path} (from item)")

        elif jname == LOOTR_JAR:
            tc_path = "assets/lootr/textures/block/trophy_chest.png"
            ts_path = "assets/lootr/textures/block/trophy_steve.png"
            src_chest = "assets/lootr/textures/entity/chest/normal.png"
            if tc_path not in names:
                if src_chest not in names:
                    raise RuntimeError(f"Missing {src_chest} in {jname}")
                updates[tc_path] = zf.read(src_chest)
                notes.append(f"+{tc_path} (from chest/normal)")
            if ts_path not in names:
                updates[ts_path] = build_lootr_trophy_steve_png()
                notes.append(f"+{ts_path}")

    return updates, notes


def _apply_resource_updates_atomic(jar_path: Path, updates: dict[str, bytes]) -> None:
    import zipfile

    fd, tmp_str = tempfile.mkstemp(prefix=".opt15-res-", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_str)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
        ) as zout:
            written: set[str] = set()
            for zi in zin.infolist():
                en = zi.filename
                if _is_sig_entry(en):
                    continue
                if en in written:
                    continue
                written.add(en)

                data = updates[en] if en in updates else zin.read(en)
                out_zi = zipfile.ZipInfo(en, date_time=FIXED_DOS_TIME)
                is_dir = en.endswith("/")
                is_jij = en.startswith("META-INF/jarjar/") and en.endswith(".jar")
                compress = zipfile.ZIP_STORED if (is_dir or is_jij or zi.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                out_zi.compress_type = compress
                out_zi.external_attr = zi.external_attr
                zout.writestr(out_zi, data, compress_type=compress)

            for new_name in sorted(updates.keys()):
                if new_name in written:
                    continue
                written.add(new_name)
                out_zi = zipfile.ZipInfo(new_name, date_time=FIXED_DOS_TIME)
                out_zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_zi, updates[new_name], compress_type=zipfile.ZIP_DEFLATED)

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _resolve_targets(raw_paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in raw_paths:
        p = Path(raw)
        if p.is_dir():
            for jn in ALL_JARS:
                cand = p / jn
                if cand.is_file():
                    found[jn] = cand
        elif p.is_file():
            if p.name in ALL_JARS:
                found[p.name] = p
        else:
            raise FileNotFoundError(f"Target path not found: {p}")
    return [found[k] for k in sorted(found.keys())]


def _run_bytecode_stage(mode: str, bc_jars: list[Path]) -> int:
    if not bc_jars:
        return 0
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="opt15-asm-") as td:
        td_path = Path(td)
        src = td_path / "PatchW2Opt15.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cp = os.pathsep.join([str(td_path), asm_cp])
        rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(td_path), str(src)], check=False)
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed with rc={rc.returncode}")
        cmd = [java, "-cp", cp, "PatchW2Opt15", mode] + [str(p) for p in bc_jars]
        res = subprocess.run(cmd, check=False)
        return res.returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave-2 OPT-15 visuals, tooltips, JEI & lang patcher (MC 26.4).")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Read-only check (exit 0 if up-to-date, 1 if pending).")
    grp.add_argument("--apply", action="store_true", help="Apply patches idempotently and atomically.")
    ap.add_argument("targets", nargs="+", help="Mods directory or explicit JAR path(s).")
    args = ap.parse_args(argv)

    mode = "apply" if args.apply else "check"
    try:
        jar_paths = _resolve_targets(args.targets)
        if not jar_paths:
            print("ERROR: no matching OPT-15 target JARs found.", file=sys.stderr)
            return 2

        bc_jars = [p for p in jar_paths if p.name in BYTECODE_JARS]
        bc_rc = _run_bytecode_stage(mode, bc_jars)
        if bc_rc not in (0, 1):
            return 2

        def _handle_res(jp: Path) -> tuple[bool, str]:
            updates, notes = _compute_resource_changes(jp)
            if not updates:
                return False, f"[RES OK] {jp.name}"
            if mode == "check":
                return True, f"[RES PENDING] {jp.name}: {', '.join(notes)}"
            _apply_resource_updates_atomic(jp, updates)
            verify_zip_integrity(jp)
            return True, f"[RES PATCHED] {jp.name}: {', '.join(notes)}"

        res_pending = False
        workers = min(8, max(1, len(jar_paths)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for pending, msg in pool.map(_handle_res, jar_paths):
                if pending:
                    res_pending = True
                print(msg)

        if mode == "apply":
            for jp in bc_jars:
                verify_zip_integrity(jp)
            return 0

        return 1 if (bc_rc == 1 or res_pending) else 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
