# OalgoCraft Age gear

## Created

- Sixteen KubeJS material tiers, each with 4 tools, 6 sword-type weapons, and 4 armor pieces: **224 gear items** total.
- **11 custom base-material items** for materials not provided by the installed mods: wrought iron, arcane steel, industrial steel, voltaic alloy, irradiated alloy, titanium, quantum crystal, celestial gold, dimensional alloy, abyssal ingot, and singularity core.
- Bronze and steel use existing common ingot tags instead of duplicating materials. Copper also uses the common ingot tag.
- **24 progression items**: 16 Age relics, 6 dimension attunements, the Age guide, and the Singularity catalyst.
- **259 gear and progression item icons** (plus 26 extra icons in `kubejs/assets/oalgocraft/textures/item/`, including the 16 `age_book_*.png` icons), **16 MC 26.4 equipment definitions** (`kubejs/assets/oalgocraft/equipment/<tier>.json`), and **32 MC 26.4 equipment armor layer textures** (`kubejs/assets/oalgocraft/textures/entity/equipment/humanoid/` and `humanoid_leggings/`), generated from per-shape templates and recolored per tier. The **32 legacy 1.21.1 armor layer textures** remain in `kubejs/assets/oalgocraft/textures/models/armor/`. English and Italian names are included.
- Shaped recipes for gear and custom materials. The recipe header lists common tags whose final merged runtime contents still need validation.
- Re-runnable texture generator: `scripts/gen_gear_textures.py`. Self-check: `scripts/check_gear.py`.

## Tier behavior

Harvest level, durability, mining speed, damage, armor, toughness, and enchantability rise by Age. Age 16 reaches 3,500 tool uses and 3,040 armor durability, with 13.0 mining speed, 35 enchantability, and 4.0 armor toughness. These are finite endgame values.

KubeJS 2101's `MutableToolTier` API does not expose a numeric harvest-level setter; the tier's drop gate is `incorrectBlocksForDropsTag`. The item spec records a monotonic 0–4 harvest level for the age-lock importer, and startup maps it to five vanilla drop-gate bands. Other stats progress at each Age.

The KubeJS API was verified on legacy MC 1.21.1 against `kubejs-neoforge-2101.7.2-build.381.jar` and upstream KubeJS branch `2101` source:

- [MutableToolTier.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/MutableToolTier.java)
- [ItemToolTierRegistryKubeEvent.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/custom/ItemToolTierRegistryKubeEvent.java)
- [ArmorMaterialBuilder.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/ArmorMaterialBuilder.java)
- [ArmorItemBuilder.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/custom/ArmorItemBuilder.java)

Minecraft 26.4 renders worn armor from `kubejs/assets/oalgocraft/equipment/<tier>.json` (16 definitions) and `kubejs/assets/oalgocraft/textures/entity/equipment/{humanoid,humanoid_leggings}/<tier>.png` (32 PNGs, 64×32 each). `scripts/gen_gear_textures.py` writes both these 26.4 assets and the 32 legacy 1.21.1 layers in `kubejs/assets/oalgocraft/textures/models/armor/`.

## Verification limits

`python scripts/check_gear.py` passes registration, texture, language, equipment-asset, armor-layer, and monotonic-stat checks. Worn armor rendering on MC 26.4 was verified in-game in `content-gear-equipment-assets` (all 16 sets on armor stands, plus the Abyssal set on a player and in the inventory with KubeJS, `oalgocraft-core`, and `oalgocraft-client`; the `humanoid_baby` layer layout for baby mobs does not yet have textures). The final merged common tag contents and crafting recipes still need an in-game check across the full mod set.
