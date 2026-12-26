# paragliders — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port Patch

- **Slug**: `paragliders`
- **Upstream repository**: https://github.com/Tictim/Paraglider
- **Branch / commit**: `dev/26.3` @ `f113db8283af0ecff7dee68433a654efc51ea629` (26.3.1)
- **License**: GNU General Public License version 3 (`GPL-3.0-only`, verified from upstream `LICENSE`)
- **Mod id / version**: `paraglider` / `26.3.1`
- **Dependencies**: `minecraft` `[26.4,26.5)` (required), `neoforge` `[26.4,)` (required) — standalone, no external mod dependencies
- **Target**: Minecraft `26.4` (native Vulkan renderer, Java `25`, class major `<= 69`), NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`
- **Built jar**: `Paraglider-neoforge-26.3.1.jar` (`653067` bytes, SHA-256 `8717c867d8c4539a7e1f71b588af0ec4907520b0adf2b725aa4b0ba8fa2529ca`, `245` classes, max major `69`, `590` entries)
- **Build and checks**: `check_jar.py: OK` (0 OpenGL/GLFW/`GlStateManager`/Fabric references, `neoforge.mods.toml` ranges `[26.4,26.5)` and `[26.4,)`, all mixin classes and JSON/mcmeta files valid). `git apply --reverse --check` passed.

Not tested in game.

## Summary of Changes
- **Build & metadata** (`build.gradle`, `gradle.properties`, `src/main/resources/META-INF/neoforge.mods.toml`): Migrated from `net.neoforged.gradle.userdev` `7.1.39` to `net.neoforged.moddev` `2.0.150` (Java 25, Gradle `9.4.1`, `neoForge {}` block with AT and runs). Set `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_version=26.4.0.32-beta`, `neo_version_range=[26.4,)`, and added the required `neoforge` dependency block in `neoforge.mods.toml`.
- **Vulkan/RenderPearl & GUI pipeline** (`ParagliderRenderTypes.java`, `StaminaWheelRenderState.java`, `ParagliderGuiLayers.java`, `BargainScreen.java`, `ParagliderSettingsScreen.java`, `StaminaWheelSettingScreen.java`, `SettingsWidgetStaminaWheelRenderer.java`):
  - Updated `RenderPipeline` import to `com.mojang.blaze3d.pipeline.RenderPipeline` and `GLOBALS_SNIPPET` to `net.minecraft.client.renderer.pipeline.RenderPipelines`.
  - Wrapped stamina wheel pipelines in `GuiPipeline` and registered static pipelines with `RenderPassLayouts.COLOR_ONLY` via `RegisterRenderPipelinesEvent#registerStaticPipeline`.
  - Replaced `AbstractTexture` with `TextureHandle` (`textureView()`, `sampler()`) in `StaminaWheelRenderState`.
  - Migrated `GuiGraphicsExtractor` screens/widgets to parameterless `extractRenderState(GuiGraphicsExtractor)`, `extractBackground(GuiGraphicsExtractor)`, `extractContents(GuiGraphicsExtractor)`, `extractWidgetRenderState(GuiGraphicsExtractor)`, and `GuiPipeline.TEXTURED`; used `graphics.mouseX()`, `graphics.mouseY()`, `graphics.partialTicks()`, `button.setVisible(...)`, and `button.isHovered() || button.isFocused()`.
  - Replaced removed `Mth.clamp(int, int, int)` with `Math.clamp`.
  - Updated `ParagliderGuiLayers.staminaWheel` to take only `GuiGraphicsExtractor` (reads `graphics.partialTicks()`).
- **Client registries, HUD, & debug info** (`ParagliderClientMod.java`, `ParagliderClientEventHandler.java`, `ParagliderDebugInfo.java`):
  - Migrated removed client registration events to `RegisterEvent` against `ClientRegistries.CONDITIONAL_ITEM_MODEL_PROPERTY_TYPE`, `ClientRegistries.PARTICLE_PROVIDER` (via `ParticleResources.instantiateSpriteParticleRegistration`), and `ClientRegistries.DEBUG_SCREEN_ENTRY`.
  - Replaced `RegisterGuiLayersEvent` / `RenderGuiLayerEvent.Pre` / `VanillaGuiLayers.CROSSHAIR` with `RegisterHudLayersEvent` / `RenderHudLayerEvent.Pre` / `VanillaHudLayers.CROSSHAIR`.
  - Converted `ParagliderDebugInfo` keys to `ResourceKey<DebugScreenEntry>` and added `DebugGroup` instances for `DebugScreenDisplayer#addToGroup`.
- **Commands, worldgen, loot, blocks, fluids, & networking**:
  - `ParagliderCommands.java`: Replaced `Commands.LEVEL_GAMEMASTERS` / `LEVEL_ADMINS` with `new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER / COMMANDS_ADMIN)`.
  - `CommonContents.java`: Replaced `SoundType.STONE` with `BlockSoundSets.STONE`.
  - `BaseStatueBlock.java`: `Fluids.WATER.getSource(true)` -> `Fluids.WATER.getSource()`.
  - `ParagliderUtils.java`: `p.canDrownInFluidType(f)` -> `f.value().canDrownIn(p)`.
  - `ParagliderLootConditions.java`: Implemented `validate(ValidationContext)` and `constantValue(ConstantConditionEvaluationContext)` (returns `null` since config values can change at runtime).
  - `NetherHornedStatue.java`: Migrated `NoiseColumn` import, `WorldGenerationContext` -> `VerticalAnchor.Context.from(...)`, and surface check to `col.isEmpty(y + 1) && col.isSolid(y)` matching vanilla `NetherFossilStructure`.
  - `UndergroundHornedStatue.java`: Migrated `NoiseColumn` import and handled nullable `NoiseColumn.SOLID` return from `col.getBlock(y)`.
  - `TarreyTownGoddessStatue.java`: Replaced `getOrCreate(TEMPLATE)` with `get(TEMPLATE)` (returning `Optional.empty()` if absent).
  - `NetUtils.java`: Replaced `buffer.registryAccess().lookupOrThrow(...)` with `buffer.ids().idMapOrThrow(...)`.
  - `MixinEnderDragonFight.java`: Removed `@Final` from non-final MC 26.4 shadow fields `dragonEvent`, `level`, and `exitPortalLocation`.
- **Data & assets**: Upstream `26.3.1` generated data (recipes including `minecraft:brewing`, loot tables, `loot_modifiers`, tags, worldgen structures, and `items/*.json`) already matches MC 26.4 / NeoForge 26.4 formats and is unchanged. All 4 mixins (`MixinLocalPlayer`, `MixinEnderDragonFight`, `MixinPlayer`, `MixinRaid`), `accesstransformer.cfg`, `enumextensions.json`, and shaders (`position_tex_color_flat.vsh/.fsh`) were verified against MC 26.4 reference sources.

## Removed or Degraded
- None. All features (paragliding, wind particles, stamina wheel + settings screen, goddess/horned statue worldgen & bargaining, heart/stamina vessels, spirit orbs, brewing recipes, debug entries, commands, and raid/dragon vessel drops) are preserved intact.
- Minor note: `NetherHornedStatue` now uses `col.isEmpty(y + 1) && col.isSolid(y)` (matching vanilla 26.4 `NetherFossilStructure`) because 26.4 `NoiseColumn` stores `SOLID` (`null`), `AIR`, or fluid states rather than distinguishing `SOUL_SAND` during column sampling.
- Note: 4 deprecation-for-removal warnings remain in upstream `Contents.java` (`DeferredRegister.create(Registry, String)`).
- Note: Upstream `build.gradle` `clientDataTest` run entry was removed when converting from UserDev to ModDevGradle `2.0.150` (`client`, `server`, and `clientData` remain configured).

## Rebuilding
From a clean clone of `Tictim/Paraglider` at `dev/26.3` (`f113db8283af0ecff7dee68433a654efc51ea629`):
```
git apply changes.patch.txt
./gradlew jar --no-daemon
```
(Requires Java 25 and Gradle `9.4.1`.)
