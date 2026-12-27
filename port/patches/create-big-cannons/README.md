# Create Big Cannons 5.11.7 — MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan Port

- **Mod ID**: `createbigcannons`
- **Version**: `5.11.7-mc26.4`
- **Output JAR**: `out/jars/createbigcannons-5.11.7-mc26.4.jar` (3,718,317 bytes)
- **SHA-256**: `E27806812810EE8C3529C26E87248B0B6F2F8A623D70FD84F22784A9ACCBCF83`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta` (`loaderVersion="[13,)"`), Java 25 (`--release 25`, bytecode major `69`), native Vulkan renderer (`RenderPearl` / SDL3).
- **Dependencies**:
  - Required: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.7,)`, `ritchiesprojectilelib [2.1.2,)`
  - Optional: `copycats [3.0.0,)`, `framedblocks [10.0.0,)`, `curios [9.2.0,)`
  - Excluded optional compat (not installed in MC 26.4 suite): `sable`, `simulated`, `aeronautics`, `offroad` (`compat/sable`, `compat/simulated`, `mixin/compat/sable`, `mixin/compat/simulated` excluded from compilation and mixin config).
- **Verification**: `python toolchain/verify_jar.py out/jars/createbigcannons-5.11.7-mc26.4.jar`
  - `PASS` — **819 classes, `max_major=69`, 0 errors, 0 warnings**
  - `check_jar_links.py rc=0` — **819 changed classes, 0 new problems**
  - Strict JSON / `mcmeta` / advancement validation: **PASS**

## Summary of Changes

1. **Build & Metadata**
   - Migrated to `port_template/` (Gradle 9.9.4, ModDevGradle 2.0.150, Java 25 `--release 25`).
   - Wired `compileOnly` against `Create-Suite-26.4`, `JEI-Suite-26.4`, `Curios-Suite-26.4`, `FramedBlocks-12.0.0`, and extracted `Registrate-MC26.4-1.6.0+nknown.jar` / `conditional-mixin-neoforge-0.6.4.jar` (not bundled).
   - Updated `META-INF/neoforge.mods.toml`, `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`), and `createbigcannons.mixins.json` (`compatibilityLevel: "JAVA_25"`, removed excluded `sable`/`simulated` mixins).
   - Excluded offline datagen classes except runtime-referenced `CBCBuilderTransformers` (stripped datagen calls while preserving all gameplay tags, properties, item registrations, and schematic requirements) and `CBCCommonMetal`.

2. **Assets & Data Schema Migration (MC 26.4)**
   - Generated **213** `assets/createbigcannons/items/*.json` item definitions (with `minecraft:has_component` for `big_cartridge` using `createbigcannons:power`).
   - Converted **72** `minecraft:recipe_unlocked` advancements from `"recipe": "..."` string to `"recipes": ["..."]` array.
   - Converted **71** vanilla `crafting_shaped` / `crafting_shapeless` recipes to MC 26.4 flat string ingredients.
   - **Gate 2 Fix (#163)**: Flattened legacy `{"item": "..."}` / `{"tag": "..."}` objects in **57** additional recipe JSONs (`mechanical_crafting`, `compacting`, `cutting`, `melting`, `milling`, `mixing`) + **8** `sequenced_assembly` sequence step files under `src/generated/resources/data/createbigcannons/recipe/` to MC 26.4 flat strings (`"mod:item"`, `"#tag"`). Passes upgraded `verify_jar.py` 0/0/0.

3. **Zero OpenGL / GLFW / GlStateManager (Native Vulkan)**
   - `CBCClientCommon`: replaced `GLFW` constants with `InputConstants.Type.KEYBOARD` / `InputConstants.KEY_C` / `InputConstants.MOUSE_BUTTON_LEFT`.
   - `GasMaskOverlay`: removed `GL11` and raw `RenderSystem` calls; migrated to `HudLayer` + `GuiGraphicsExtractor.blit(GuiPipeline.TEXTURED, ...)`.
   - `CannonSmokeParticle`, `FallbackCannonSmokeParticle`, `SplinterParticle`, `SparkParticle`: removed all `GlStateManager`, `RenderSystem`, `Tesselator`, `BufferBuilder`, and custom `ParticleRenderType` shaders; migrated to MC 26.4 `SingleQuadParticle` (`getLayer()`, `extractRotatedQuad`, `getLightCoords`, trailing `RandomSource` on all `ParticleProvider`s).
   - `CBCRenderTypes`, `CBCRenderingParts`, `CBCVertexFormatElements`, `LightingRemix`: migrated to Vulkan-safe `RenderTypes` / `GpuFormat` descriptors.
   - `EntityGoggleOverlayRenderer`, `*FuzeScreen`, `AutocannonAmmoContainerScreen`, JEI categories: migrated to `GuiGraphicsExtractor` (`Matrix3x2fStack` 2D pose), `0xFF` alpha text colors, SDL3 1-based mouse helpers, `GuiPipeline.TEXTURED`.
   - Entity renderers (`AutocannonProjectileRenderer`, `BigCannonProjectileRenderer`, `DropMortarShellRenderer`, `PrimedPropellantRenderer`, `ShrapnelBurstRenderer`, `GrapeshotBurstRenderer`, `CannonCarriageRenderer`): migrated to `EntityRenderState` + `SubmitNodeCollector`.

4. **MC 26.4 / NeoForge 26.4 / Create 6.0.11 Core APIs**
   - Renamed `ResourceLocation` -> `Identifier`, `RenderType` -> `rendertype.RenderType`, `BlockAndTintGetter`, `ParticleStatus`, `GameRules`, `SoundType` -> `BlockSoundSet`/`BlockSoundSets`, `PushReaction.BLOCK` -> `IMMOVEABLE`, `PushReaction.NORMAL` -> `PUSH_PULL`, `PushReaction.PUSH_ONLY` -> `PUSH`, `TriState` -> `net.minecraft.util.TriState`, `LightTexture` -> `LightCoordsUtil`.
   - Remapped Create 6.0.11 / Catnip / Ponder / FramedBlocks 12 / Curios 18 packages (`catnip.api.*`, `ponder.api.client.*`, `com.simibubi.create.foundation.render.{CachedBuffers,MultiBufferSource}`, `io.github.xfacthd.framedblocks.*`, `ICurioRenderer.register`).
   - Migrated `IItemHandler` / `IFluidHandler` / `FluidTank` to NeoForge 26.4 `ResourceHandler<ItemResource/FluidResource>` + `SnapshotJournal` + `Transaction.openRoot()` and Create 6.0.11 `CreateFluidTank`.
   - Migrated `saveAdditional`/`loadAdditional`/`loadWithComponents` to `ValueOutput`/`ValueInput` + `TagValueInput`/`TagValueOutput`, `SavedData` to `SavedDataType` + `Codec`, `ItemStack` NBT via `CBCUtils.saveStackOptional`/`parseStackOptional`.
   - Migrated `CustomExplosion.Impl` to implement MC 26.4 `Explosion` interface directly (wrapping `ServerExplosion` for server detonation, exposing `getToBlow()`/`getHitPlayers()`).
   - Migrated `level.isClientSide` -> `isClientSide()`, `level.random` -> `getRandom()`, `Mth.clamp` -> `Math.clamp`, `ModConfig.Type` -> `LOCAL`/`SYNCED`, `ItemInteractionResult`/`InteractionResultHolder` -> `InteractionResult`, `SimpleJsonResourceReloadListener<JsonElement>`, `RecipeSerializer` record, `RecipeHolder<Recipe<?>>(ResourceKey<Recipe<?>>, ...)`, `Block.affectNeighborsAfterRemoval`, 4-arg `getCloneItemStack`, 5-arg `Item.appendHoverText`.
   - Updated `CBCClientNeoForge` (`RegisterHudLayersEvent`, `VanillaHudLayers`, `AddClientReloadListenersEvent`, `RegisterParticleGroupsEvent`, `ConfigurationScreen`), `CBCCommonNeoForgeEvents` (`AddServerReloadListenersEvent`, `BreakBlockEvent`, `Capabilities.Item`), `NetworkPlatform` (`ClientPacketDistributor.sendToServer`).
   - Optional compat: `FramedCollapsibleCopycatBlockArmorProperties` kept cleanly compatible with FramedBlocks 12 (`FRAMED_COLLAPSIBLE_COPYCAT_BLOCK` removed upstream); `CBCCuriosRenderers` wired to `ICurioRenderer.DEFAULT`; `Sable`/`Simulated`/`Aeronautics`/`Offroad` excluded cleanly.

## Known Runtime / Follow-up Notes for Verifier (Gates 3–4)
- **Live Mixin verification**: `createbigcannons.mixins.json` targets vanilla MC 26.4, Create 6.0.11, RPL 2.1.2, and FramedBlocks 12 — verify all mixins apply cleanly during Gate 3 server boot and Gate 4 Vulkan client boot (especially `client.CameraMixin`, `client.LevelRendererMixin`, `client.EntityRenderDispatcherMixin`, `client.RPLClientHandlersMixin`, `client.GoggleOverlayRendererMixin`, and `compat.create.*`).
- **Particle provider registration**: `ParticlesPlatform.register(...)` is currently a no-op stub pending wiring via `RegisterEvent`/`RegisterParticleGroupsEvent` if custom particle visuals need verifying in Gate 4.
- **JEI category visuals**: `CannonCastGuiElement` and `BasinFoundryLidElement` use 2D item icons (`graphics.item(...)`) instead of legacy 3D `GuiGameElement.of(PartialModel)` builders.
- **Optional Aero/Sable compat**: Excluded because Aero/Sable are not yet ported to MC 26.4; can be re-enabled in Phase 2 when `sable`/`simulated` land.
