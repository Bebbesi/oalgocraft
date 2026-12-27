# `alexsdelight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `alexsdelight`
- **Version**: `26.4-1.4.2`
- **JAR**: `alexsdelight-neoforge-26.4-26.4-1.4.2.jar` (`56338` B, SHA-256 `E16D58FE868FF497110989B48B985F5A06AC8BBBCCDCF9039EE4FACF0EA31641`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# alexsdelight (Alex's Delight) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/Baisylia/Alexs-Delight`
- **Branch / Starting commit:** `main` @ `9bec2a4`
- **Mod ID / Version:** `alexsdelight` `26.4-1.4.2`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `farmersdelight`, `alexsmobs`
- **Artifact:** `out/jars_r5/alexsdelight-neoforge-26.4-26.4-1.4.2.jar` (56,135 bytes; SHA-256 `39AAFAFD5F85CF90A5C20453EAD85D6292EBB5563088B39EE6FF4245EA9ACA1C`)
- **Verification:** `verify_jar.py`: `PASS` (3 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/`GlStateManager`, `check_jar_links.py`: 0 new problems). Assets/data audit: 23/23 items with `assets/alexsdelight/items/*.json`, `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `en_us.json` 100% coverage (23/23).
- **Tested in game:** No (compiled and verified with `verify_jar.py` + static audits only)

## Changes
- **Build & metadata (`build.gradle`, `settings.gradle`, `gradle.properties`, `META-INF/neoforge.mods.toml`, `pack.mcmeta`):**
  - Migrated from 1.18 ForgeGradle to ModDevGradle `2.0.150` / Gradle `9.9.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`), compiling against `FarmersDelight-Suite-26.4.jar` and `AlexsMobs-Suite-26.4.jar`.
  - Replaced `META-INF/mods.toml` with `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `farmersdelight`, `alexsmobs`).
  - Updated `pack.mcmeta` to MC 26.4 `min_format: 104`, `max_format: 129`.
- **Java code (`AlexsDelight.java`, `ModItems.java`, `ModFoods.java`):**
  - Migrated `AlexsDelight` to NeoForge `IEventBus` constructor injection and `BuildCreativeModeTabContentsEvent` (populating `CreativeModeTabs.FOOD_AND_DRINKS` and `ModCreativeTabs.TAB_FARMERS_DELIGHT`).
  - Migrated `ModItems` to `DeferredRegister.Items#registerItem` (setting item registry keys automatically) and replaced removed `BowlFoodItem` with `.stacksTo(16).craftRemainder(Items.BOWL).usingConvertsTo(Items.BOWL)`.
  - Migrated `ModFoods` to MC 26.4 `FoodProperties` + `Consumable` (`Consumables.defaultFood()`, `ApplyStatusEffectsConsumeEffect`, `MobEffects.NAUSEA`, `ModEffects.NOURISHMENT`).
- **Data & assets:**
  - Renamed plural data folders to singular MC 26.4 paths (`recipe/`, `loot_table/`, `tags/item/`).
  - Migrated all 40 recipes (`crafting_shapeless`, `smelting`/`smoking`/`campfire_cooking`, `farmersdelight:cooking`, `farmersdelight:cutting`) to MC 26.4 flat string ingredients, `{id, count}` results, and NeoForge `c:` tags (`#c:tools/knife`, `#c:foods/leafy_green`, `#c:crops/*`, `#c:foods/bread`).
  - Migrated the 2 `alexsmobs` entity loot table overrides (`bison.json`, `bunfungus.json`) to MC 26.4 `modifier`/`type`/`minecraft:uniform`/`minecraft:enchanted_count_increase`.
  - Generated 23 `assets/alexsdelight/items/*.json` item definitions for all registered items.
