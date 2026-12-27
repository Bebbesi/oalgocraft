# `darkerdepths` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `darkerdepths`
- **Version**: `2.1.6`
- **JAR**: `darkerdepths-neoforge-26.4-2.1.6.jar` (`1809585` B, SHA-256 `84A3E68AFF84A3D5B21AE5271C1B9A47C037035452229CB19AB390758A995DEA`)
- **Owning Suite**: `Biomes-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Darker Depths (`darkerdepths`) — NeoForge 26.4 Port

> **Status: BUILT & STATICALLY / BYTECODE-LINK VERIFIED — NOT TESTED IN GAME.**
> **License & Attribution:** `CC-BY-NC-3.0` ([Creative Commons Attribution-NonCommercial 3.0 Unported](https://creativecommons.org/licenses/by-nc/3.0/)). Original work by `futurenp` / Darker Depths contributors: https://github.com/futurenp/DarkerDepths (base commit `fa07a19194`, branch `1.21.1`). Changes made for MC 26.4 / NeoForge `26.4.0.32-beta` / Java 25 are summarized below; **non-commercial use only**. Code/text-metadata patch only (`changes.patch.txt`; excludes binary `gradle-wrapper.jar`, `gradlew`, `gradlew.bat`, textures, sounds, and jars).

## Built Artifact

| Field | Value |
|---|---|
| Artifact filename | `out/jars_r5/darkerdepths-neoforge-26.4-2.1.6.jar` |
| Base upstream | https://github.com/futurenp/DarkerDepths (`1.21.1` @ `fa07a19194`) |
| Mod ID / Version | `darkerdepths` `2.1.6` |
| License | `CC-BY-NC-3.0` |
| Target | Minecraft `[26.4,26.5)`, NeoForge `[26.4,)` (built against `26.4.0.32-beta`, ModDev `2.0.150`, Gradle `9.9.4`, Java 25 `--release 25`) |
| Dependencies | `geckolib [5.0.0,)` (compiled against live `GeckoLib-Suite-26.4.jar` + `gradle/geckolib-interface-injections.json`) |
| Bytecode & link verify | `241` classes, max classfile major `69` (Java 25), `0` OpenGL/GLFW/`GlStateManager`, `verify_jar.py` -> `PASS` (`errors=0, warnings=0`), `check_jar_links.py` -> `rc=0` (`241 changed classes, 0 new problems`) |
| Asset/JSON/Lang audit | `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `en_us_keys=212` (`100%` block/item coverage: `missing_block_lang=0`, `missing_item_lang=0`) |
| Game test status | **Not tested in game.** |

## Round 5 Critical Audit & Fixes Applied

1. **CRITICAL Mixin Fix (`ServerGamePacketListenerImplMixin.java`)**:
   - In MC 26.4, `ServerGamePacketListenerImpl.handleMovePlayer(ServerboundMovePlayerPacket)` was refactored to delegate movement validation to `handlePlayerPositionChange(DDDFFZZ)V` and has zero `dstore` instructions. The original `@ModifyVariable(method = "handleMovePlayer(...)", at = @At("STORE"), ordinal = 10)` would have crashed at runtime with `InvalidInjectionException` (`defaultRequire = 1`).
   - Retargeted `@ModifyVariable` to `handlePlayerPositionChange(DDDFFZZ)V`, where `ordinal = 10` matches `movedDist` (slot 28), preserving Soul Binding movement exemption cleanly.
   - Verified `BlockLightEngineMixin` (`private int getEmission(long, BlockState)`), `PlayerMixin`, and `RotatedPillarBlockMixin` against MC 26.4 bytecode.
2. **CRITICAL Worldgen/Datapack Safety (`build.gradle`)**:
   - Because custom MC 1.21.1 worldgen/carver/structure/processor Java classes (`DDFeatures`, `DDWorldCarvers`, `DDStructureTypes`, `DDStructureProcessorTypes`) are excluded in this MC 26.4 port, shipping `src/generated/resources/data/darkerdepths/worldgen/**`, `neoforge/biome_modifier/**`, and biome/structure-dependent `advancement/{visited,activities}/**` would fail datapack registry loading on world creation (`Unknown registry key: darkerdepths:...`).
   - Excluded those dead worldgen/biome-modifier/visited-advancement JSON folders in `sourceSets.main.resources`, ensuring 0 datapack parse errors and 100% DH 3.4.1 / SeedGen 0.9.1 safety.
3. **MC 26.4 Advancement & `pack.mcmeta` Schema Fixes**:
   - Migrated all `194` `data/darkerdepths/advancement/recipes/**/*.json` files from legacy `"recipe": "..."` to MC 26.4 `"recipes": ["..."]` in `minecraft:recipe_unlocked` criteria.
   - Updated `pack.mcmeta` from legacy `pack_format: 48` to MC 26.4 `min_format: 104`, `max_format: 129`.
4. **100% `en_us.json` Coverage**:
   - Added 18 missing block/item localization keys (`aridrock_speleothem`, `darkslate_speleothem`, `duskrock_speleothem`, `grimestone_speleothem`, `glowshroom_cap`, `glowshroom_wall`, `grime_deepslate`, `petrified_wall_hanging_sign`, `petrified_wall_sign`, `wall_void_soul_torch`, `quickrope`, `speleothem`, `stiletto_dash`, `stiletto_recharge`) to `assets/darkerdepths/lang/en_us.json` (`212` keys total, `0` missing).

## Kept Subsystems & Known Limitations

- **Kept:** All blocks, items, entities, GeckoLib 5.6 models/renderers/particles, attachments/data components, enchantments, potions/effects, creative tabs, recipes, loot tables, and 4 verified mixins (`PlayerMixin`, `RotatedPillarBlockMixin`, `ServerGamePacketListenerImplMixin`, client `BlockLightEngineMixin`).
- **Excluded / Deferred:** Worldgen, biomes, carvers, structures, TerraBlender/Biolith biome injection, retrogen, `HuskMixin` (`checkHuskSpawnRules` removed in 26.4), `SableCommonEventsMixin`, `FireBlock.setFlammable` (private in 26.4), Void Soul Jar dispenser behavior, and fog modifier stubs (`FogManager` / `BiomeFogModifier` / `EffectFogModifier` / `ScorcherFlashModifier`).
- **2 Gradle compile warnings:** `DeferredRegister.create(Registry<T>, String)` deprecation (`DDBlockEntityTypes.java`, `DDMobEffects.java`).
