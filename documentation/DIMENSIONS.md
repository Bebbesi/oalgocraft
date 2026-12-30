# OalgoCraft Dimensions

OalgoCraft **v1.0.73** maps **47 dimensions** across its 16 Ages in `config/oalgocraft/ages.json` (**6** custom `oalgocraft:*` realms plus **41** vanilla and modded dimensions, including `latexcraft:latex_dimension`, `nuclearcraftneohaul:nuclear_wasteland`, `creatingspace:*`, and `quantum_quarry:*`). All six custom `oalgocraft:*` dimensions live under `kubejs/data/oalgocraft/` for Minecraft 26.4 NeoForge and are validated offline with [scripts/check_dimensions.py](../scripts/check_dimensions.py).

## Pack-Wide Dimension Map (`config/oalgocraft/ages.json`)

| Age | Dimension IDs |
| --- | --- |
| Age 01 (Primitive) | `minecraft:overworld` |
| Age 04 (Bronze) | `the_bumblezone:the_bumblezone` |
| Age 05 (Iron) | `aether:the_aether`, `bloxysstructures:adventure_realm`, `twilightforest:twilight_forest` |
| Age 06 (Nether) | `minecraft:the_nether`, `undergarden:undergarden` |
| Age 07 (Renaissance) | `oalgocraft:age07`, `crimson_curse:drill`, `irons_spellbooks:pocket_dimension` |
| Age 09 (Electrical) | `oalgocraft:age09`, `latexcraft:latex_dimension` |
| Age 10 (End) | `minecraft:the_end`, `nuclearcraftneohaul:nuclear_wasteland` |
| Age 11 (Digital) | `ad_astra:earth_orbit`, `ad_astra:moon`, `ad_astra:moon_orbit`, `ae2:spatial_storage`, `compactmachines:compact_world`, `creatingspace:earth_orbit`, `creatingspace:moon_orbit`, `creatingspace:the_moon`, `deeperdarker:otherside`, `quantum_quarry:end_dimension_mock`, `quantum_quarry:nether_dimension_mock`, `quantum_quarry:overworld_dimension_mock`, `wcwt:practice` |
| Age 12 (Space) | `ad_astra:glacio`, `ad_astra:glacio_orbit`, `ad_astra:mars`, `ad_astra:mars_orbit`, `ad_astra:mercury`, `ad_astra:mercury_orbit`, `ad_astra:venus`, `ad_astra:venus_orbit`, `creatingspace:mars`, `creatingspace:mars_orbit`, `creatingspace:venus`, `eternal_starlight:starlight` |
| Age 13 (Divine) | `oalgocraft:age13`, `macabre:limbo`, `macabre:the_pit` |
| Age 14 (Dimensional) | `oalgocraft:age14`, `arphex:the_crawling`, `arphex:the_webrooms` |
| Age 15 (Oblivion) | `oalgocraft:age15` |
| Age 16 (Endgame) | `oalgocraft:age16` |

### Worldgen & Notable Modded Dimension Notes (`v1.0.26`)

- **Overworld (`minecraft:overworld` — Age 1):** Generated with **Terratonic + Biomes O' Plenty** (colliding root Terralith overworld definitions removed in `#282`/`#292` so Tectonic Terratonic terrain always takes precedence), paired with **Distant Horizons 3.4.1 + SeedGen 0.9.1** for long-range Vulkan LODs and an asymmetric **15-minute day / 5-minute night** cycle (`config/oalgocraft/day_night_cycle.json`, `#1054`).
- **Macabre (`macabre:the_pit`, `macabre:limbo` — Age 13):** Blood Moon chat announcements and sky effects are strictly scoped to Macabre dimensions (`#286`), keeping the Overworld unaffected; Vulkan render-pass sky texture uploads are preloaded safely (`#281`, `#294`).
- **Compact Machines (`compactmachines:compact_world` — Age 11):** Spatial pocket-factory dimension; room previews are disabled by default (`#305`) and MC 26.4 screen double-blur CTDs and exit-teleport issues are resolved (`#308`, `#339`).

---

## Custom Dimensions Quick Reference (`oalgocraft:*`)

| Age | Dimension ID | Display Name | Dimension Type | Noise Settings | Biomes | Y Range | Time / Light |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Age 07 (Renaissance) | `oalgocraft:age07` | The Alchemist's Reach | `oalgocraft:age07` | `oalgocraft:age07` | `oalgocraft:age07_crystal_spires`, `oalgocraft:age07_arcane_groves` | `0..255` | Fixed `13200` (twilight), skylight `true`, ambient `0.2` |
| Age 09 (Electrical) | `oalgocraft:age09` | The Voltaic Wastes | `oalgocraft:age09` | `oalgocraft:age09` | `oalgocraft:age09_copper_badlands`, `oalgocraft:age09_fulgurite_crags` | `-64..319` | Dynamic day/night, skylight `true`, ambient `0.05` |
| Age 13 (Divine) | `oalgocraft:age13` | The Celestial Realm | `oalgocraft:age13` | `oalgocraft:age13` | `oalgocraft:age13_sunlit_archipelago`, `oalgocraft:age13_radiant_sanctum` | `0..255` | Fixed `6000` (noon), skylight `true`, ambient `0.35` |
| Age 14 (Dimensional) | `oalgocraft:age14` | The Fractured Realm | `oalgocraft:age14` | `oalgocraft:age14` | `oalgocraft:age14_shattered_rifts`, `oalgocraft:age14_prismatic_chaos` | `0..255` | Fixed `18000`, skylight `false`, ambient `0.06` |
| Age 15 (Oblivion) | `oalgocraft:age15` | Oblivion | `oalgocraft:age15` | `oalgocraft:age15` | `oalgocraft:age15_void_corruption`, `oalgocraft:age15_abyssal_wastes` | `0..255` | Fixed `18000`, skylight `false`, ambient `0.0` |
| Age 16 (Endgame) | `oalgocraft:age16` | The Singularity | `oalgocraft:age16` | `oalgocraft:age16` | `oalgocraft:age16_singularity_core` | `0..255` | Fixed `6000`, skylight `false`, ambient `0.15` |

---

## Age 07 — The Alchemist's Reach (Renaissance)

- **Dimension ID:** `oalgocraft:age07`
- **Dimension Type:** `oalgocraft:age07` (`effects: minecraft:overworld`, `fixed_time: 13200`, `has_skylight: true`, `ambient_light: 0.2`, `bed_works: false`, `respawn_anchor_works: true`)
- **Noise Settings:** `oalgocraft:age07`
- **Biomes:**
  - `oalgocraft:age07_crystal_spires`
  - `oalgocraft:age07_arcane_groves`

### Look
Floating stone and calcite islands suspended over the void under an eternal purple-and-teal twilight sky. `age07_crystal_spires` features calcite caps, amethyst and prismarine veins, and towering amethyst crystal spires (`oalgocraft:age07_amethyst_spires`) accented by `minecraft:enchant` particles. `age07_arcane_groves` softens the archipelago with moss-blanketed islands, cherry trees, meadow flowers, and drifting `minecraft:warped_spore` particles.

### Dangers
- Void fall hazard between floating islands (no bottom bedrock floor).
- Perpetual twilight allows hostile spawns (`witch`, `enderman`, `skeleton`, and `breeze`) whenever block light is `0–7`.
- Beds explode; respawn anchors are supported (`respawn_anchor_works: true`).

### What It's For
Renaissance-era exploration, alchemy, and early magical resource gathering: abundant amethyst geodes (`minecraft:amethyst_geode`), lapis/emerald veins (`oalgocraft:age07_lapis_quartz_ore`), and prismarine/sea-lantern clusters (`oalgocraft:age07_prismarine_clusters`), plus scenic sky-island bases.

---

## Age 09 — The Voltaic Wastes (Electrical)

- **Dimension ID:** `oalgocraft:age09`
- **Dimension Type:** `oalgocraft:age09` (`effects: minecraft:overworld`, dynamic time, `has_skylight: true`, `ambient_light: 0.05`, `bed_works: true`, `respawn_anchor_works: false`)
- **Noise Settings:** `oalgocraft:age09` (full `-64..319` depth, `sea_level: 50`, `ore_veins_enabled: true`)
- **Biomes:**
  - `oalgocraft:age09_copper_badlands`
  - `oalgocraft:age09_fulgurite_crags`

### Look
A brooding, storm-swept wasteland beneath dark slate thunderclouds and ozone-gray fog, with frequent rain/thunderstorms (`has_precipitation: true`) and ambient `minecraft:electric_spark` particles. `age09_copper_badlands` mixes coarse dirt, terracotta, and exposed/oxidized copper strata around shallow basins; `age09_fulgurite_crags` rises into tuff, basalt, and blackstone ridges studded with raw copper blocks and oxidized copper lightning-rod spires (`oalgocraft:age09_lightning_spires`).

### Dangers
- Heavy creeper presence (`creeper` is the highest-weight spawn, becoming charged during thunderstorms), backed up by `breeze`, `skeleton`, `spider`, `zombie`, `witch`, and `phantom` in the crags.
- Deep cave carvers and canyons (`cave`, `cave_extra_underground`, `canyon`) and underground lava lakes create treacherous vertical drops.

### What It's For
Electrical Age industrial mining: boosted surface and underground copper veins (`oalgocraft:age09_copper_vein_rich`, `oalgocraft:age09_copper_vein_deep`, plus vanilla large ore veins), rich redstone deposits (`oalgocraft:age09_redstone_rich`), iron, coal, gold, and diamond strata for powering generators, wiring, and machines.

---

## Age 13 — The Celestial Realm (Divine)

- **Dimension ID:** `oalgocraft:age13`
- **Dimension Type:** `oalgocraft:age13` (`effects: minecraft:overworld`, `fixed_time: 6000`, `has_skylight: true`, `ambient_light: 0.35`, `bed_works: true`, `respawn_anchor_works: false`)
- **Noise Settings:** `oalgocraft:age13`
- **Biomes:**
  - `oalgocraft:age13_sunlit_archipelago`
  - `oalgocraft:age13_radiant_sanctum`

### Look
Bright golden-white sky islands bathed in permanent noon sunlight (`fixed_time: 6000`, `ambient_light: 0.35`). `age13_sunlit_archipelago` pairs warm golden meadow grass and calcite/diorite stone with crystal-cyan springs, wildflowers, and drifting `minecraft:end_rod` particles. `age13_radiant_sanctum` transitions into smooth quartz, gold-trimmed plazas, `minecraft:glow` motes, and luminous quartz-and-sea-lantern pillars (`oalgocraft:age13_radiant_pillars`).

### Dangers
- Void fall hazard between high-altitude sky islands.
- Despite the peaceful daylight, celestial guardians (`breeze`, `blaze`, and `phantom`) patrol the sanctums and shaded overhangs.

### What It's For
Divine Age sanctuary and high-tier material gathering: gold ore and raw gold veins (`oalgocraft:age13_celestial_gold_ore`), quartz and glowstone pockets (`oalgocraft:age13_quartz_vein`), peaceful livestock/bees, and sunlit citadel construction.

---

## Age 14 — The Fractured Realm (Dimensional)

- **Dimension ID:** `oalgocraft:age14`
- **Dimension Type:** `oalgocraft:age14` (`effects: minecraft:the_nether`, `fixed_time: 18000`, `has_skylight: false`, `ambient_light: 0.06`, `coordinate_scale: 2.0`, `bed_works: false`, `respawn_anchor_works: true`)
- **Noise Settings:** `oalgocraft:age14` (custom jagged noise mixed into `minecraft:end/base_3d_noise`)
- **Biomes:**
  - `oalgocraft:age14_shattered_rifts`
  - `oalgocraft:age14_prismatic_chaos`

### Look
Unstable, torn-apart floating shards, jagged ribs, and fractured monoliths of blackstone, deepslate, tuff, purpur, end stone, and crying obsidian. Thick magenta-violet (`age14_shattered_rifts`) and acid-teal (`age14_prismatic_chaos`) dimensional fog hangs in low light, filled with swirling `minecraft:reverse_portal` and `minecraft:portal` particles and crying-obsidian/purple-glass spires (`oalgocraft:age14_crying_obsidian_spikes`).

### Dangers
- Low light (`ambient_light: 0.06`, no skylight) and high monster spawn tolerance (`monster_spawn_light_level: 10`).
- Chaotic overhangs and sheer void drops with erratic terrain geometry.
- Dense populations of `enderman`, `endermite`, `phantom`, `blaze`, `breeze`, `witch`, `skeleton`, and `creeper`.
- Beds explode; respawn anchors work (`respawn_anchor_works: true`).

### What It's For
Dimensional Age exploration and late-game resource extraction: diamond and emerald ores embedded in blackstone/deepslate (`oalgocraft:age14_dimensional_diamond_ore`), shroomlight/amethyst clusters (`oalgocraft:age14_shroomlight_clusters`), and spatial-rift traversal challenges.

---

## Age 15 — Oblivion (Oblivion)

- **Dimension ID:** `oalgocraft:age15`
- **Dimension Type:** `oalgocraft:age15` (`effects: minecraft:the_nether`, `fixed_time: 18000`, `has_skylight: false`, `ambient_light: 0.0`, `coordinate_scale: 4.0`, `bed_works: false`, `respawn_anchor_works: false`)
- **Noise Settings:** `oalgocraft:age15` (sparse skeletal islands with `-0.45` density offset)
- **Biomes:**
  - `oalgocraft:age15_void_corruption`
  - `oalgocraft:age15_abyssal_wastes`

### Look
A corrupted, near-void abyssal world in near-total darkness (`ambient_light: 0.0`) with oppressive black-violet and crimson-charcoal fog. Sparse, deeply eroded deepslate and blackstone islands hang above empty void, encrusted with sculk, obsidian, soul soil, magma veins, and towering obsidian monoliths (`oalgocraft:age15_obsidian_monoliths`), accompanied by `minecraft:sculk_soul` and `minecraft:ash` particles.

### Dangers
- **Maximum hostility:** `monster_spawn_light_level: 15` and `monster_spawn_block_light_limit: 15` — torches do **not** prevent mob spawns.
- **No safe respawn:** Both beds and respawn anchors fail (`bed_works: false`, `respawn_anchor_works: false`).
- `minecraft:sculk_patch_deep_dark` places sculk catalysts and shriekers capable of summoning Wardens alongside heavy spawns of `wither_skeleton`, `enderman`, `ghast`, `blaze`, `magma_cube`, and `phantom`.
- Wide void chasms between narrow, crumbling islands plus soul fire and magma traps.

### What It's For
High-risk Oblivion Age survival gauntlet: scattered ancient debris (`oalgocraft:age15_ancient_debris_ore`), gilded blackstone, sculk blocks, obsidian, and combat trials leading into the endgame.

---

## Age 16 — The Singularity (Endgame)

- **Dimension ID:** `oalgocraft:age16`
- **Dimension Type:** `oalgocraft:age16` (`effects: minecraft:the_end`, `fixed_time: 6000`, `has_skylight: false`, `ambient_light: 0.15`, `bed_works: false`, `respawn_anchor_works: false`)
- **Noise Settings:** `oalgocraft:age16` (`minecraft:end_islands` central landmass + vast void ring)
- **Biomes:**
  - `oalgocraft:age16_singularity_core`

### Look
Timeless, weatherless cosmic void (`effects: minecraft:the_end`) anchored by a single central floating landmass of blackstone, polished blackstone, obsidian, crying obsidian, and gilded blackstone around `(0, 0)`, surrounded by a massive ~1,000-block void expanse. Sparse obsidian-and-sea-lantern obelisks (`oalgocraft:age16_singularity_obelisks`) frame the arena while `minecraft:end_rod` particles hang motionless in the dark.

### Dangers
- Pure void surround — knockback off the central landmass is fatal without flight or ender recovery.
- Minimal ambient mob clutter (`disable_mob_generation: true`, rare `enderman` only) so the central platform stays clean for the final boss encounter.
- Beds and respawn anchors do not work (`bed_works: false`, `respawn_anchor_works: false`).

### What It's For
The Endgame final boss arena (`(0, 64..96, 0)` region) and Age 16 climax beyond time and weather.

---

## Validation

Run the offline datapack validator against the generated vanilla reports (`python scripts/vanilla_reports.py`):

```powershell
python scripts/check_dimensions.py
# Or specify an explicit vanilla data generator output folder:
python scripts/check_dimensions.py --reports <path_to_generated_dir>
```

## Optional Modded Mob Recommendations (Not in Datapack JSON)

Datapack JSONs intentionally reference **only vanilla `minecraft:*` IDs** so they never fail worldgen loading if a mod entity ID changes. If the KubeJS / BiomeModifier team wants to layer modded mobs onto these biomes later, suitable pack mods already present include:

- **Age 07 (`oalgocraft:age07_*`)**: *Ars Nouveau*, *Iron's Spells 'n Spellbooks*, *Hexerei* / *Eidolon* magical/arcane mobs.
- **Age 09 (`oalgocraft:age09_*`)**: *Creeper Overhaul* storm variants, *Alex's Mobs* / *PneumaticCraft* / *Immersive Engineering* hazards.
- **Age 13 (`oalgocraft:age13_*`)**: *The Aether* / *Deep Aether* sky creatures and valkyrie/angelic guardians.
- **Age 14 (`oalgocraft:age14_*`)**: *Draconic Evolution*, *Occultism*, *Weeping Angels*, *Species* dimensional entities.
- **Age 15 (`oalgocraft:age15_*`)**: *L_Ender's Cataclysm*, *Mowzie's Mobs*, *Bosses of Mass Destruction*, *Legendary Monsters*, *Rotten Creatures*.
- **Age 16 (`oalgocraft:age16_singularity_core`)**: Dedicated final boss spawn via core mod / KubeJS boss encounter script at `(0, y, 0)`.
