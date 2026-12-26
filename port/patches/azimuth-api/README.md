# Azimuth API (`azimuth-api`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **JAR**: `out/jars/azimuth-1.4.10-mc26.4.jar`
- **Mod ID / Version**: `azimuth` / `1.4.10-mc26.4`
- **SHA-256**: `14E6E2C9AFF47E3559BBA2D0B4C32722A2A96A18D3AA523030EEE07C0F74F9FE`
- **Source**: `sources/azimuth-api/decompiled/` (`azimuth-1.4.10.jar`)
- **Java / Bytecode**: Java 25 (`--release 25`, max class major `69`)
- **Verifier**: `verify_jar.py` -> **PASS** (78 classes, 0 errors, 0 warnings, 0 new link problems)
- **Downstream unblocked**: `create-bits-n-bobs`, `create-more-girder`

## Key Changes
1. **Metadata & Assets**:
   - Updated `META-INF/neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, optional `create="[6.0.11,)"`.
   - Updated `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`.
   - Updated `azimuth.mixins.json`: `compatibilityLevel: "JAVA_25"`.
   - Added `assets/azimuth/items/ponder_coordinate.json`.
2. **Create 6.0.11 / Catnip 26.4 / Ponder 26.4 Migration**:
   - Remapped `net.createmod.catnip.*` -> `net.createmod.catnip.api.*`, `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`, `PonderUI` -> `net.createmod.ponder.impl.client.gui.PonderUI`, `PonderScene` -> `net.createmod.ponder.api.client.scene.PonderScene`, `PonderTooltipHandler` -> `net.createmod.ponder.impl.client.tooltip.PonderTooltipHandler`, `PonderSceneRegistry` -> `net.createmod.ponder.impl.client.registration.PonderSceneRegistry`, `ClientFontHelper` -> `net.createmod.catnip.api.client.lang.ClientFontHelper`.
   - `PonderScene.getId()` -> `getIdentifier()`; `PartialModel.modelLocation()` -> `modelId()`.
   - `net.minecraft.client.renderer.MultiBufferSource` -> `com.simibubi.create.foundation.render.MultiBufferSource`.
   - Wired `toolchain/nested_libs/Registrate-MC26.4-1.6.0+nknown.jar` as `compileOnly`.
3. **MC 26.4 / Vulkan / Java 25**:
   - `ResourceLocation` -> `Identifier`; `GuiGraphics` -> `GuiGraphicsExtractor` with `Matrix3x2fStack` and `0xFF` alpha text.
   - `FontSheet` & `Microfont`: removed `RenderSystem.enableBlend/disableBlend/setShaderColor` — now uses `GuiGraphicsExtractor.blit(GuiPipeline.TEXTURED, ..., color)`.
   - `QuadTransformer`: rewritten against MC 26.4 `BakedQuad` + `BakedQuadHelper`.
   - `AzimuthClient`: switched from removed Catnip `BaseConfigScreen` to NeoForge `ConfigurationScreen`.
   - `BlockEvent.BreakEvent` -> `BreakBlockEvent`; `Criterion` -> `net.minecraft.advancements.triggers.Criterion`; `InventoryChangeTrigger` / `ItemPredicate` updated; `CompoundTag` UUID & int getters updated; `.isClientSide()`.
   - `SmartBlockEntityMixin`: replaced hot-path `.values().stream()...` with plain loops; fixed `(Object)this` mixin casts.
   - `RegistrateOTERFix`: added `@Shadow` for `addListener`.
   - `AzimuthEvents`: explicit `@EventBusSubscriber(modid = "azimuth")`.
   - Note: `SafeBlockEntityRendererMixin` & `PonderCoordinateRenderer` debug text adapted cleanly for MC 26.4 `SubmitNodeCollector`/`BlockEntityRenderState`.
