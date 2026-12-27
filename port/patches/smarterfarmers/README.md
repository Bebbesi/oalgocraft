# `smarterfarmers` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `smarterfarmers`
- **Version**: `26.4-2.2.4`
- **JAR**: `smarterfarmers-neoforge-26.4-26.4-2.2.4.jar` (`63042` B, SHA-256 `4D537FE5921804FEC233E2877F8BA7886EF7202F8CC0367C4F003385BF1B4238`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# smarterfarmers (Smarter Farmers) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/MehVahdJukaar/SmarterFarmers`
- **Branch / Starting commit:** `1.21` @ `3eadc84`
- **Mod ID / Version:** `smarterfarmers` `26.4-2.2.4`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `moonlight` (`Supplementaries-Suite-26.4.jar`)
- **Artifact:** `out/jars_r5/smarterfarmers-neoforge-26.4-26.4-2.2.4.jar` (63,042 bytes; SHA-256 `4D537FE5921804FEC233E2877F8BA7886EF7202F8CC0367C4F003385BF1B4238`)
- **Verification:** `verify_jar.py --skip-links`: `PASS` (17 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/`GlStateManager`). Static audit: `entries=48`, `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `plural_dirs=0`.
- **Tested in game:** No (compiled and verified with `verify_jar.py` + static audits only)

## Changes
- **Build & metadata (`build.gradle`, `gradle.properties`, `neoforge/src/main/resources/META-INF/neoforge.mods.toml`, `neoforge/src/main/resources/pack.mcmeta`, `common/src/main/resources/smarterfarmers-common.mixins.json`):**
  - Migrated multi-loader project to ModDevGradle `2.0.150` / Gradle `9.9.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`), compiling `common` + `neoforge` sources against `Supplementaries-Suite-26.4.jar` (`moonlight`).
  - Updated `neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`), `pack.mcmeta` (`min_format: 104`, `max_format: 129`), and mixin `compatibilityLevel: "JAVA_25"`.
- **MC 26.4 & NeoForge 26.4 API migrations:**
  - `EatFoodGoal.java`, `SmarterFarmers.java`: replaced protected `level.random` field accesses with `level.getRandom()`, updated `Consumable` / `ItemParticleOption` (`ItemStackTemplate.fromNonEmptyStack`), and villager package `net.minecraft.world.entity.npc.villager.Villager`.
  - `SFPlatformStuffImpl.java`: replaced removed `BlockPos#getCenter()` with `Vec3.atCenterOf(belowPos)` and removed `ItemAbilities.HOE_TILL` with direct farmland conversion / `Items.IRON_HOE.useOn(c)`.
  - `SmarterFarmersForge.java`: updated `TagsUpdatedEvent` to `event.getRegistries()` and `!event.shouldUpdateStaticData()`.
  - Updated `FarmTaskLogic.java`, `SFHarvestFarmland.java`, `FarmTaskDebugRenderer.java`, `QuarkIntegration.java`, and mixins (`DebugRendererMixin`, `SecondaryPoiSensorMixin`, `UseBonemealMixin`, `VillagerMixin`) for MC 26.4.
