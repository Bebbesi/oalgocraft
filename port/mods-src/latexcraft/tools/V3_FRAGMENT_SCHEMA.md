# LatexCraft V3 Fragment Schema & Java Module Contract

> **Owner:** `lc1-v3-bootstrap` (`tools/merge_v3_fragments.py`)
> **Fragment Directory:** `port/mods-src/latexcraft/tools/v3_fragments/<worker_id>.json`
> **Target Runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` (classfile <= 69)

To avoid merge conflicts across parallel Wave 1 and Wave 2 workers, **only `lc1-v3-bootstrap` edits**:
- `src/main/java/com/latexcraft/LatexCraft.java`
- `src/main/java/com/latexcraft/ModCreativeTab.java`
- `src/main/java/com/latexcraft/v3/ModV3Bootstrap.java` (auto-generated)
- `src/main/java/com/latexcraft/v3/client/ModV3ClientBootstrap.java` (auto-generated)
- `src/main/java/com/latexcraft/v3/ModV3CreativeEntries.java` (auto-generated)
- `src/main/resources/assets/latexcraft/lang/en_us.json` & `it_it.json`
- Shared `src/main/resources/data/minecraft/tags/**` & shared `c:` / `latexcraft:` tags
- Shared `src/main/resources/data/latexcraft/dimension/latex_dimension.json` (coordinated with `lc1-wg-noise-cav`)
- Shared `src/main/resources/assets/latexcraft/sounds.json` additions (coordinated with `lc1-sound-fix`, which owns all existing base entries)

Every other worker drops **one** JSON file at:
```text
port/mods-src/latexcraft/tools/v3_fragments/<worker_id>.json
```
Example: `tools/v3_fragments/lc1_molten_fluid.json`, `tools/v3_fragments/lc1_mach_vulc_ext.json`, `tools/v3_fragments/lc1_bio_lush_10.json`.

> **CRITICAL HYGIENE RULES (enforced by `GlobalZeroDefectAuditTest` & `DedicatedServerSideSafetyTest`):**
> 1. **UTF-8 WITHOUT BOM** (`encoding="utf-8"`, LF `\n`). Never save with UTF-8 BOM.
> 2. **NEVER** place any `*_fragment*` file under `src/main/resources/` (`GlobalZeroDefectAuditTest` fails immediately if found!).
> 3. **NEVER** reference client classes (`net.minecraft.client.*`, `com.mojang.blaze3d.*`, or any `com.latexcraft.*.client.*` class) from any common/server package. Every client module **MUST** live inside a `.client.` package (e.g., `com.latexcraft.v3.machine.vulcanizer.client.VulcanizerClientV3`).
> 4. **100% `lang_en` <-> `lang_it` parity** including identical format placeholders (`%s`, `%d`, `%1$s`, etc.).
> 5. **MC 26.4 Singular Tag Folders ONLY:** `block`, `item`, `fluid`, `entity_type`, `damage_type`, `worldgen/biome` (NEVER legacy plural `blocks`, `items`, `fluids`, `entity_types`, `worldgen/biomes`).

---

## 1. Complete JSON Fragment Schema

All top-level fields except `worker` (recommended) are optional — omit sections your module does not need.

```json
{
  "schema_version": 1,
  "worker": "lc1-mach-vulc-ext",
  "bootstrap_modules": [
    {
      "class": "com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3",
      "method": "register",
      "game_events_method": "registerGameEvents",
      "order": 50
    }
  ],
  "client_modules": [
    {
      "class": "com.latexcraft.v3.machine.vulcanizer.client.ModVulcanizerExtruderV3Client",
      "method": "initClient",
      "order": 50
    }
  ],
  "creative_tab_items": {
    "machines": [
      "industrial_vulcanizer",
      "polymer_extruder"
    ]
  },
  "lang_en": {
    "block.latexcraft.industrial_vulcanizer": "Industrial Vulcanizer",
    "block.latexcraft.polymer_extruder": "High-Pressure Polymer Extruder",
    "subtitles.latexcraft.v3_vulcanizer_hum": "Industrial vulcanizer hums"
  },
  "lang_it": {
    "block.latexcraft.industrial_vulcanizer": "Vulcanizzatore Industriale",
    "block.latexcraft.polymer_extruder": "Estrusore Polimerico ad Alta Pressione",
    "subtitles.latexcraft.v3_vulcanizer_hum": "Vulcanizzatore industriale ronza"
  },
  "tags": {
    "minecraft:block/mineable/pickaxe": [
      "latexcraft:industrial_vulcanizer",
      "latexcraft:polymer_extruder"
    ],
    "minecraft:block/needs_iron_tool": [
      "latexcraft:industrial_vulcanizer",
      "latexcraft:polymer_extruder"
    ],
    "c:item/ores/iron": [
      "latexcraft:vulcanized_iron_ore"
    ],
    "latexcraft:worldgen/biome/is_latex_dimension": [
      "latexcraft:v3_lush_primeval_rubber_rainforest"
    ]
  },
  "biome_entries": [
    {
      "biome": "latexcraft:v3_lush_primeval_rubber_rainforest",
      "category": "lush",
      "parameters": {
        "temperature": [0.35, 0.75],
        "humidity": [0.55, 1.0],
        "continentalness": [0.10, 0.55],
        "erosion": [-0.35, 0.35],
        "depth": 0.0,
        "weirdness": [-1.0, 1.0],
        "offset": 0.0
      },
      "surface_rules_hints": {
        "top": "latexcraft:glossy_obsidian_turf",
        "top_alt": "latexcraft:velvet_moss_block",
        "subsurface": "latexcraft:rubber_dirt",
        "deep": "latexcraft:vulcanized_basalt",
        "steep": "latexcraft:vulcanized_basalt",
        "ceiling": "latexcraft:vulcanized_basalt",
        "shore": "latexcraft:pearlescent_latex_shale"
      }
    }
  ],
  "sounds_extra": {
    "v3_vulcanizer_hum": {
      "subtitle": "subtitles.latexcraft.v3_vulcanizer_hum",
      "sounds": [
        {
          "name": "latexcraft:v3/vulcanizer_hum",
          "volume": 0.45,
          "attenuation_distance": 12
        }
      ]
    }
  }
}
```

---

## 2. Field-by-Field Reference

### 2.1 `bootstrap_modules` -> `com.latexcraft.v3.ModV3Bootstrap`

Called from `LatexCraft` constructor:
- `ModV3Bootstrap.registerAll(modEventBus)` — runs immediately after `ModRegistries.registerAll(modEventBus)`.
- `ModV3Bootstrap.registerGameEvents(NeoForge.EVENT_BUS)` — runs during common game-bus setup.

**Accepted entry formats:**
1. **String shorthand:**
   - `"com.latexcraft.v3.ore.vanilla.ModVanillaDimOresV3"` -> calls `ModVanillaDimOresV3.register(modEventBus)`
   - `"com.latexcraft.v3.foo.ModFooV3#init"` -> calls `ModFooV3.init(modEventBus)`
   - `"com.latexcraft.v3.foo.ModFooV3#init()"` -> calls zero-arg `ModFooV3.init()`
2. **Object form (recommended when setting `order` or `game_events_method`):**
   - `class` *(required string)*: Fully-qualified Java class name under `com.latexcraft.v3...` (MUST NOT contain `.client.`).
   - `method` *(optional string, default `"register"`)*: Static method invoked inside `registerAll(IEventBus modEventBus)`. Set to `null` / `""` if the module only registers game-bus events.
   - `zero_arg` *(optional bool, default `false`)*: If `true`, invokes `Class.method()` with no arguments instead of `Class.method(modEventBus)`.
   - `game_events_method` *(optional string, default `null`)*: Static method invoked inside `registerGameEvents(IEventBus gameEventBus)` (e.g., `"registerGameEvents"` or `"registerEvents"`). Supports `"method()"` suffix for zero-arg calls.
   - `order` *(optional int, default `100`)*: Deterministic ascending registration priority (ties sorted alphabetically by class name). Recommended bands:
     - `10` = Fluids (`lc1-molten-fluid`)
     - `20` = Ores & Minerals (`lc1-dim-van-ores`, `lc1-new-minerals`)
     - `30` = Trees, Flora, Geology, Structural & Decor Blocks
     - `50` = Machines, BlockEntities, Menus, RecipeTypes
     - `60` = Entities, Mobs, Bosses (Wave 2)
     - `70` = Weapons, Armor, Relics, Tools (Wave 2)
     - `80` = Worldgen features, Structures, Commands, Compat
   - `optional` *(optional bool, default `false`)*: Default `false` emits a direct compile-time checked call (`Class.method(modEventBus);`). Set `true` ONLY for optional/soft-compat classes that may not exist on the classpath (invoked via safe reflection).

**Java Common Module Contract:**
```java
package com.latexcraft.v3.example;

import com.latexcraft.ModIds;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredRegister;

public final class ModExampleV3 {
    public static final DeferredRegister.Blocks BLOCKS = DeferredRegister.createBlocks(ModIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS = DeferredRegister.createItems(ModIds.MOD_ID);

    private ModExampleV3() {}

    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        // Also attach modEventBus listeners here (capabilities, payloads, attributes, spawn placements)
    }

    // Optional: only needed if you also set "game_events_method": "registerGameEvents"
    public static void registerGameEvents(IEventBus gameEventBus) {
        // Attach NeoForge.EVENT_BUS gameplay listeners here
    }
}
```
> **IMPORTANT:** Do **NOT** register into `ModRegistries.ITEMS` or `ModRegistries.BLOCKS` (those are asserted to stay strictly v1 by `Wave3PerfectionTest`!). Create your own `DeferredRegister` instances in your V3 module class, exactly like v2 modules (`ModFluidsV2`, `ModDimensionV2`, `ModTanksV2`).

---

### 2.2 `client_modules` -> `com.latexcraft.v3.client.ModV3ClientBootstrap`

Called from `LatexCraft` constructor **strictly inside `if (FMLEnvironment.getDist().isClient())`** right after `LatexClientSetup`, `LatexV2ClientSetup`, and `LatexFbxPolishInit`.

**Accepted entry formats:**
1. **String shorthand:**
   - `"com.latexcraft.v3.fluid.client.MoltenLatexFluidClient"` -> calls `MoltenLatexFluidClient.initClient(modEventBus)`
   - `"com.latexcraft.v3.fluid.client.MoltenLatexFluidClient#registerClientEvents"` -> calls `MoltenLatexFluidClient.registerClientEvents(modEventBus)`
   - `"com.latexcraft.v3.client.atmosphere.LatexDimensionAtmosphereV3#register()"` -> calls zero-arg `LatexDimensionAtmosphereV3.register()`
2. **Object form:**
   - `class` *(required string)*: Fully-qualified Java class name. **MUST** contain a `.client.` package segment (e.g., `com.latexcraft.v3.machine.vulcanizer.client.VulcanizerClientV3` or `com.latexcraft.v3.client.goo.GooCoatingClientV3`) so `DedicatedServerSideSafetyTest` recognizes it as client-only!
   - `method` *(optional string, default `"initClient"`)*: Static method invoked on `Dist.CLIENT`.
   - `zero_arg` *(optional bool, default `false`)*: If `true`, calls `Class.method()` with no arguments instead of `Class.method(modEventBus)`.
   - `order` *(optional int, default `100`)*: Ascending initialization order.
   - `optional` *(optional bool, default `false`)*: Direct call by default; reflection if `true`.

**Java Client Module Contract:**
```java
package com.latexcraft.v3.example.client;

import net.neoforged.bus.api.IEventBus;

public final class ModExampleV3Client {
    private ModExampleV3Client() {}

    public static void initClient(IEventBus modEventBus) {
        // Register MenuScreens (RegisterMenuScreensEvent), EntityRenderers, BlockEntityRenderers,
        // Fluid client extensions (RegisterClientExtensionsEvent / RegisterFluidModelsEvent),
        // Item tints, Keybinds, or NeoForge.EVENT_BUS client FX listeners.
    }
}
```

---

### 2.3 `creative_tab_items` -> `com.latexcraft.v3.ModV3CreativeEntries`

Merged deterministically into `ModV3CreativeEntries.CURATED_V3_ITEM_IDS` and appended into `ModCreativeTab.MAIN_TAB` ("LatexCraft") immediately after v1 + v2 items (deduplicated automatically).

**Accepted formats:**
1. **Categorized object (recommended):**
   ```json
   "creative_tab_items": {
     "machines": ["industrial_vulcanizer", "polymer_extruder"],
     "fluids": ["molten_latex_bucket"]
   }
   ```
2. **Flat list of item IDs** (assigned to `"misc"` category):
   ```json
   "creative_tab_items": ["vulcanized_iron_ore", "abyssal_iron_ore"]
   ```
3. **List of objects:**
   ```json
   "creative_tab_items": [
     {"id": "industrial_vulcanizer", "category": "machines"}
   ]
   ```

Item IDs may be bare paths (`"molten_latex_bucket"`) or namespaced (`"latexcraft:molten_latex_bucket"`); both normalize to lowercase `[a-z0-9_]+` paths under `latexcraft`.

**Canonical V3 Creative Tab Category Order:**
`machines`, `fluids`, `ores`, `minerals`, `trees`, `flora`, `geology`, `structure`, `decor`, `weapons`, `armor`, `tools`, `consumables`, `relics`, `spawn_eggs`, `misc`.

---

### 2.4 `lang_en` & `lang_it` -> `assets/latexcraft/lang/en_us.json` & `it_it.json`

- JSON object mapping `"translation.key": "Localized String"`.
- Both `lang_en` and `lang_it` **MUST** contain the exact same set of keys with matching format placeholders (`%s`, `%d`, `%1$s`, `%.1f`, etc.).
- Merged alphabetically (`sort_keys=True`), 2-space indent, UTF-8 without BOM.
- Never overwrite existing v1/v2 base keys unless strictly required (conflicts between two fragments with different values fail validation).

---

### 2.5 `tags` -> `data/<ns>/tags/<type>/<path>.json`

- JSON object mapping `"<namespace>:<singular_registry_type>/<tag_path>"` to a list of tag values.
- Examples:
  - `"minecraft:block/mineable/pickaxe"` -> `data/minecraft/tags/block/mineable/pickaxe.json`
  - `"minecraft:block/needs_diamond_tool"` -> `data/minecraft/tags/block/needs_diamond_tool.json`
  - `"minecraft:block/logs"` -> `data/minecraft/tags/block/logs.json`
  - `"minecraft:block/leaves"` -> `data/minecraft/tags/block/leaves.json`
  - `"minecraft:block/blocks_motion_no_leaves"` -> `data/minecraft/tags/block/blocks_motion_no_leaves.json`
  - `"minecraft:fluid/lava"` -> `data/minecraft/tags/fluid/lava.json`
  - `"c:block/ores/iron"` -> `data/c/tags/block/ores/iron.json`
  - `"c:item/ores/iron"` -> `data/c/tags/item/ores/iron.json`
  - `"latexcraft:worldgen/biome/is_latex_dimension"` -> `data/latexcraft/tags/worldgen/biome/is_latex_dimension.json`
  - `"latexcraft:worldgen/biome/is_lush_latex"` -> `data/latexcraft/tags/worldgen/biome/is_lush_latex.json`
- Each value may be a string (`"latexcraft:vulcanized_iron_ore"`, `"#latexcraft:is_lush_latex"`) or an optional entry object (`{"id": "latexcraft:...", "required": false}`).
- Always writes `"replace": false` and preserves existing base entries untouched.

---

### 2.6 `biome_entries` -> `data/latexcraft/dimension/latex_dimension.json`

Used by all 5 Wave 1 biome workers (`lc1_bio_lush_10`, `lc1_bio_volc_10`, `lc1_bio_aqua_10`, `lc1_bio_crys_10`, `lc1_bio_cave_10`) and coordinated with `lc1-wg-noise-cav` (`tools/build_62_biome_router.py`).

Each entry is an object:
- `biome` *(required string)*: Full biome ID, e.g. `"latexcraft:v3_lush_primeval_rubber_rainforest"`.
- `parameters` *(required object)*: All 7 MC 26.4 `multi_noise` parameter keys (`temperature`, `humidity`, `continentalness`, `erosion`, `depth`, `weirdness`, `offset`). Each axis may be a single float (`0.0`) or a 2-element `[min, max]` range (`[-0.5, 0.5]`); `offset` is a float (typically `0.0`).
  - Surface biomes: `depth: 0.0` (or `[0.0, 0.0]`).
  - Deep cavern biomes (`lc1-bio-cave-10`): `depth: [0.25, 1.0]` (or `[0.25, 1.1]`).
- Optional helper metadata (ignored/stripped when writing vanilla `latex_dimension.json`, read by `lc1-wg-noise-cav`'s `build_62_biome_router.py`):
  - `category`: `"lush"` | `"volc"` | `"aqua"` | `"crys"` | `"cave"`
  - `surface_rules_hints`: `{ "top", "top_alt", "subsurface", "deep", "steep", "ceiling", "shore" }` (optional per-biome map of solid `#minecraft:blocks_motion_no_leaves` block IDs `latexcraft:<id>`, either nested on each `biome_entries` item or as top-level `"surface_rules_hints": { "latexcraft:<biome>": { ... } }` — both are safely ignored by `merge_v3_fragments.py`)
  - `weight`: optional relative area weight hint (float, default `1.0`)

**Cooperation with `lc1-wg-noise-cav`:**
- By default, `merge_v3_fragments.py` **preserves** parameter values for biome IDs already present in `latex_dimension.json` (so running `merge_v3_fragments.py` after `build_62_biome_router.py` will NEVER clobber `lc1-wg-noise-cav`'s balanced 6D multi-noise routing!), while cleanly inserting any new biome IDs not yet in `latex_dimension.json`.
- Pass `--force-biome-params` to overwrite fragment-managed biome parameters from fragments, or `--skip-biomes` to let `build_62_biome_router.py` manage `latex_dimension.json` exclusively.

---

### 2.7 `sounds_extra` -> `assets/latexcraft/sounds.json`

- **ONLY for brand-new V3 sound events!** Do **NOT** place existing v1/v2 sound event keys here — `lc1-sound-fix` owns all existing entries in `sounds.json`, and `merge_v3_fragments.py` refuses to overwrite pre-existing base sound entries!
- Every `sounds_extra` event **MUST**:
  - Include `"subtitle": "subtitles.latexcraft.<key>"` (with matching keys in BOTH `lang_en` and `lang_it`).
  - Keep every sound entry `"volume"` <= `1.0` (recommended: `0.25–0.55` for ambient/machine loops, `0.60–0.85` for SFX).
  - Reference valid 44.1 kHz mono `.ogg` files under `assets/latexcraft/sounds/` (stereo allowed only under `music/`), peak <= `-1.5 dBFS`, zero clipping.

---

## 3. Running & Validating the Merger

Always run via `py -3.14` from `port/mods-src/latexcraft`:

```powershell
# Validate all fragments without modifying any files
py -3.14 tools/merge_v3_fragments.py --check

# Preview changes without writing
py -3.14 tools/merge_v3_fragments.py --dry-run

# Perform deterministic merge
py -3.14 tools/merge_v3_fragments.py

# Strict CI/verification merge (fails on any parity, missing OGG, or conflict warning)
py -3.14 tools/merge_v3_fragments.py --strict
```
