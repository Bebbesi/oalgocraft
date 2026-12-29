# LatexCraft — Architecture, Contracts & Verification Plan

**Target Platform:** Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Java `25` · Gradle `9.4.1` (`net.neoforged.moddev` `2.0.150`)
**Mod ID:** `latexcraft` · **Artifact:** `build/libs/latexcraft-1.0.0.jar`

---

## 1. Design Goals & Standalone Guarantee

LatexCraft is a **100% standalone** gameplay, wearable, and building mod that optionally elevates its experience when companion mods are present:

| Companion Mod | Mod ID | Integration Scope | Runtime Guard |
|---|---|---|---|
| Industrial Foregoing | `industrialforegoing` | Shared `c:latex` fluid tag, conditional recipes (`neoforge:mod_loaded`), Vulcanizer/Vat fluid interop | `ModList.get().isLoaded("industrialforegoing")` (zero hard imports) |
| Curios API | `curios` | Optional `head`, `necklace`, `body`, `hands`, `feet` slots alongside vanilla armor slots | `ModList.get().isLoaded("curios")` (guarded `CuriosCompat`) |
| FBX Skins | `fbxskins` | Real-time skinned 3D wearables layered on player FBX avatars + live D-ring/hand bone anchors | `ModList.get().isLoaded("fbxskins")` + vanilla `LatexArmorLayer` fallback |
| Just Enough Items | `jei` | Recipe viewer categories (`Vulcanizer`, `Latex Tap`) & wearable/leash ingredient info pages | `@JeiPlugin` soft discovery only (zero hard imports in core code) |

Every item, block, fluid, workstation, weapon, trap, collar/leash mechanic, and visual effect remains fully functional without any optional mod installed.

---

## 2. Gameplay Loop & Content Architecture

### 2.1 Liquid Latex Extraction (`com.latexcraft.fluid`)
- **`LiquidLatexFluid`** (`liquid_latex`, `liquid_latex_flowing`, `liquid_latex_block`, `liquid_latex_bucket`): viscous creamy-white fluid extending `BaseFlowingFluid` (NeoForge 26.4 `Fluid.Properties` / `ExtendedFluidProperties` + `IClientFluidExtensions` / `RegisterFluidModelsEvent`; note `FluidType` was removed in NeoForge 26.4).
- **`LatexTapBlock` & `LatexTapBlockEntity`** (`latex_tap`): mounts horizontally on `#minecraft:logs`, drips liquid latex into a `LatexVatBlock` below or fills empty glass bottles into `raw_latex_bottle` on right-click.
- **`LatexVatBlock` & `LatexVatBlockEntity`** (`latex_vat`): stores up to `4000 mB` (configurable), supports tap inflow, bucket/bottle I/O, and NeoForge 26.4 `Capabilities.Fluid.BLOCK` (`ResourceHandler<FluidResource>`).

### 2.2 Vulcanization & Core Ingredients (`com.latexcraft.machine`, `com.latexcraft.compat.ifcompat`)
- **`VulcanizerBlock` / `BlockEntity` / `Menu` / `Screen` / `VulcanizerRecipe`** (`vulcanizer`): cures liquid latex / `raw_latex_bottle` with catalysts (sulfur, charcoal, iron, dye) using furnace fuel or optional `Capabilities.Energy.BLOCK` FE into `latex_sheet`, `vulcanized_rubber`, `rubber_steel_ingot`, and `latex_goo_ball`.
- **Core Ingredients (9):** `raw_latex_bottle`, `latex_sheet`, `vulcanized_rubber`, `rubber_steel_ingot`, `rubber_steel_nugget`, `latex_goo_ball`, `filter_cartridge`, `steel_ring`, `latex_strap`.
- **`IndustrialForegoingCompat`:** maps `c:latex` (`industrialforegoing:latex` & `latexcraft:liquid_latex`) seamlessly into the Vat and Vulcanizer when IF is loaded.

### 2.3 Wearables & Armor (`com.latexcraft.item.armor`, `com.latexcraft.compat.curios`)
- **Materials:** `LATEX` (flexible, glossy, dyeable via `LATEX_COLOR` + `LATEX_GLOSS`) and `RUBBER_STEEL` (high defense between Diamond & Netherite, strong knockback resistance & toughness).
- **Gear (15 wearables incl. collar/leash):**
  - `gas_mask` & `tactical_gas_mask`: blocks Poison, Wither, Nausea, Blindness/Darkness gas effects + Water Breathing powered by `FILTER_CHARGE` (recharged with `filter_cartridge`); tactical adds Night Vision toggle and higher protection.
  - `latex_catsuit_chest` & `latex_catsuit_leggings`: dyeable high-gloss suit, lightning/shock resistance, pair agility bonus, subtle sprint squeak cue.
  - `latex_harness`: chest armor or Curios `body`, knockback resistance & toughness, collar/leash synergy.
  - `latex_gloves`: Curios `hands` (or offhand fallback), attack speed & mining haste.
  - `latex_boots` & `latex_heels`: armor feet or Curios `feet`; **goo trap immunity**, fall absorption (`boots`), jump/stomp knockback & rhythmic `heel_click` on hard blocks (`heels`).
  - `rubber_steel_helmet`, `rubber_steel_chestplate`, `rubber_steel_leggings`, `rubber_steel_boots`: full armored set with goo immunity (`rubber_steel_boots`), knockback rebound, and shock resistance.
- **`WearableHelper` & `CuriosCompat`:** unified equipped-item query across armor + Curios slots, `hasGooImmunity(LivingEntity)`, and `getEquippedColor(ItemStack)`.

### 2.4 Weapons & Goo Sprayer (`com.latexcraft.item.weapon`, `com.latexcraft.entity`)
- `rubber_steel_baton`: fast shockwave knockback + brief Slowness/Weakness stun (`baton_shock`).
- `rubber_steel_maul`: heavy hammer with falling/right-click AoE elastic slam (`rubber_bounce`, zero self-damage).
- `latex_whip`: `5.5`-block reach (`ENTITY_INTERACTION_RANGE`), right-click pull/snap (`whip_crack`), **+50% bonus damage vs goo-snared targets**.
- `rubber_steel_blade`: glossy greatsword/katana with right-click elastic parry/rebound.
- `goo_sprayer` + `latex_goo_projectile`: consumes `latex_goo_ball`, fires glossy goo glob creating temporary `latex_goo_trap` puddles and snaring targets (`goo_squelch`).

### 2.5 Blocks, Traps & Anchor Post (`com.latexcraft.block`)
- **Decorative Glossy Suite (9):** `black_latex_block`, `crimson_latex_block`, `pink_latex_block`, `cyan_latex_block`, `white_latex_block`, `smoked_latex_block`, `latex_panel`, `latex_tiles`, `hazard_rubber_block`.
- **Functional Blocks (8):** `padded_latex_block` (-80% fall damage), `rubber_block` (0 fall damage + elastic rebound, sneak cancels), `rubber_steel_block`, `rubber_steel_grate` (cutout), `latex_goo_trap` (snare bypassed by latex/rubber-steel footwear + optional temporary decay), `pressure_goo_mine` (3x3 goo splat), `solid_goo_block` (viscous sinking cube), `tether_post` (leash anchor D-ring).

### 2.6 Consent-First Collar & Elastic Leash (`com.latexcraft.leash`)
- `latex_collar`, `reinforced_collar`, `latex_leash`: wear collar in Curios `necklace` or head/fallback slot; attach leash to mobs or **explicitly consenting players** (`/latexcraft leash allow | deny | trust <player> | untrust <player> | release | status`).
- **Safety Guarantee:** Collared players can break free immediately at any moment (`Shift+K` or `/latexcraft leash release`), and leashes hard-snap beyond `24` blocks (configurable) or across dimensions.
- **`LeashPhysics`:** pure-Java damped Hooke's-law spring solver.
- **`LeashNetwork`:** `LeashSyncPayload` (`CustomPacketPayload`) syncing active edges `(entityId, holderEntityId, tetherPosOptional, colorArgb)` to `LeashClientCache`.

---

## 3. 3D Callie FBX Pipeline & Client Rendering

### 3.1 7 Skinned FBX Wearables (`assets/latexcraft/models/fbx/` & `textures/fbx/`)
Fitted millimeter-accurately to the reference Callie avatar (`GROUND = 1.501`, Blender `-Z` forward / `+Y` up) with layered outward clearances to prevent z-fighting:
1. `gas_mask.fbx` (rigged to `Head`, hidden in local first-person camera; subtle optional `GasMaskHudOverlay` rim)
2. `latex_catsuit.fbx` (+1.5–2.2 mm body clearance)
3. `latex_harness.fbx` (+4.5–6.0 mm clearance — layers cleanly over bare body or catsuit)
4. `latex_gloves.fbx` (+2.5 mm forearm/hand/finger weights)
5. `latex_boots.fbx` (+3.5 mm calf/shin shaft, `z=0` floor contact)
6. `latex_heels.fbx` (sculpted stiletto arch, `z=0` floor contact)
7. `latex_collar.fbx` (`Neck` bone, +3 mm neck clearance, front steel D-ring anchor)

Each piece ships 1024×1024 PBR textures (`<piece>_{base,n,s}.png`) following LabPBR/glossy conventions and zero bundled reference body meshes.

### 3.2 FBX Layer Engine & Vanilla Fallback (`com.latexcraft.client.fbx`, `com.latexcraft.client.render`)
- **`FbxWearableManager`:** lazily bakes all 7 FBX assets via `dev.fbxskins.model.SkinBaker.bake(...)` when `fbxskins` is present and supports resource reloads.
- **`FbxRetargeter` (pure Java):** exact 1:1 skinning (`M_target * inv(M_bind)`) when source == Callie proportions, plus `Role`-based limb-length ratio retargeting for arbitrary custom player avatars.
- **`FbxBoneAccessor`:** thread-safe live world-space `NECK` D-ring and `HAND` grip anchor cache (`500 ms` stale timeout) driving `LatexLeashRenderer`'s glossy catenary cord.
- **`LatexArmorLayer`:** vanilla player fallback overlays automatically skipped per-slot when `FbxWearableLayer` renders that slot on an FBX avatar.

---

## 4. Shared Scaffold Contract (`com.latexcraft`)

- **`ModIds`:** all 62 canonical content IDs (`FLUID_IDS`, `INGREDIENT_IDS`, `WEARABLE_IDS`, `WEAPON_IDS`, `ENTITY_IDS`, `BLOCK_IDS`, `SOUND_IDS`), optional mod IDs, `id(String)`, `full(String)`, `isValidPath(String)`.
- **`ModRegistries`:** concrete `DeferredRegister` instances (`ITEMS`, `BLOCKS`, `FLUIDS`, `BLOCK_ENTITIES`, `MENUS`, `ENTITY_TYPES`, `DATA_COMPONENTS`, `RECIPE_TYPES`, `RECIPE_SERIALIZERS`, `SOUNDS`, `CREATIVE_TABS`, `PARTICLE_TYPES`, `ATTACHMENT_TYPES`) + `registerAll(IEventBus)`.
- **`ModDataComponents`:** `LATEX_COLOR` (`Integer` ARGB), `LATEX_GLOSS` (`Float` `0..1`), `FILTER_CHARGE` (`Integer`), `LEASH_TARGET` (`String`), plus pure clamping helpers.
- **`ModSounds`:** all 8 `SoundEvent` holders matching `sounds.json`.
- **`ModConfig`:** `COMMON` & `CLIENT` specs with safe default-returning accessors for unit tests.
- **`ModCreativeTab`:** auto-collects every item in `ModRegistries.ITEMS`.
- **`LatexCraft`:** `@Mod("latexcraft")` entry point wiring registries, configs, and integration hooks.

---

## 5. Verification & QA Plan

1. **Java Compilation & Packaging:** `gradle :compileJava :jar --no-daemon --console=plain` producing `build/libs/latexcraft-1.0.0.jar` with zero stray `libs/*.jar`, `blender_work`, or `Callie.fbx` files inside.
2. **JUnit 5 Suite (`src/test/java/com/latexcraft/**`):** pure-logic & contract coverage for `ModIds`, fluid/vat/vulcanizer math, wearable immunities/dye/Curios fallback, weapon formulas, trap/bounce mechanics, leash consent/Hooke's-law/snap/codec roundtrips, and `FbxRetargeter` + `FbxBoneAccessor` invariants.
3. **Asset, Data & Localization Audit:** JSON/TOML/mcmeta syntax & duplicate-key check, 100% block/item model & MC 26.4 `items/*.json` coverage, valid OGG Vorbis audio headers, standalone + IF-conditional recipe validation, Curios slot tag validation, and 100% `en_us.json` == `it_it.json` key parity.
4. **3D Visual & `SkinBaker` QA:** 4-view + close-up renders of all 7 wearables on Callie plus live `SkinBaker.bake(...)` execution verifying zero exceptions, valid `Role` mappings, PBR textures, and clean bounding boxes.
5. **MC 26.4 Boot Smoke Test:** safe client launch verification alongside `fbxskins`, `Curios`, and `Titanium/IF` confirming clean load with zero missing models, missing sounds, or registry errors.
