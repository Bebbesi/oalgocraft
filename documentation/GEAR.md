# OalgoCraft Age gear

## Created

- Sixteen KubeJS material tiers, each with 4 tools, 6 sword-type weapons, and 4 armor pieces: **224 gear items** total.
- **11 custom base-material items** for materials not provided by the installed mods: wrought iron, arcane steel, industrial steel, voltaic alloy, irradiated alloy, titanium, quantum crystal, celestial gold, dimensional alloy, abyssal ingot, and singularity core.
- Bronze and steel use existing common ingot tags instead of duplicating materials. Copper also uses the common ingot tag.
- **24 progression items**: 16 Age relics, 6 dimension attunements, the Age guide, and the Singularity catalyst.
- **259 original 16×16 item icons** and **32 armor layer textures**, generated from per-shape templates and recolored per tier. English and Italian names are included.
- Shaped recipes for gear and custom materials. The recipe header lists common tags whose final merged runtime contents still need validation.
- Re-runnable texture generator: `scripts/gen_gear_textures.py`. Self-check: `scripts/check_gear.py`.

## Tier behavior

Harvest level, durability, mining speed, damage, armor, toughness, and enchantability rise by Age. Age 16 reaches 3,500 tool uses and 3,040 armor durability, with 13.0 mining speed, 35 enchantability, and 4.0 armor toughness. These are finite endgame values.

KubeJS 2101's `MutableToolTier` API does not expose a numeric harvest-level setter; the tier's drop gate is `incorrectBlocksForDropsTag`. The item spec records a monotonic 0–4 harvest level for the age-lock importer, and startup maps it to five vanilla drop-gate bands. Other stats progress at each Age.

The KubeJS API was verified against the installed `kubejs-neoforge-2101.7.2-build.381.jar` and upstream KubeJS branch `2101` source:

- [MutableToolTier.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/MutableToolTier.java)
- [ItemToolTierRegistryKubeEvent.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/custom/ItemToolTierRegistryKubeEvent.java)
- [ArmorMaterialBuilder.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/ArmorMaterialBuilder.java)
- [ArmorItemBuilder.java](https://raw.githubusercontent.com/KubeJS-Mods/KubeJS/2101/src/main/java/dev/latvian/mods/kubejs/item/custom/ArmorItemBuilder.java)

Minecraft 26.4 equipment assets live under `kubejs/assets/oalgocraft/equipment/` and `kubejs/assets/oalgocraft/textures/entity/equipment/` alongside the legacy `textures/models/armor/` layer directory.

## Verification limits

`python scripts/check_gear.py` passes registration, texture, language, armor-layer, and monotonic-stat checks. The final common tag contents have not been tested in a live merged registry because Minecraft was not started. Gear recipes and worn armor appearance therefore still need an in-game check.
