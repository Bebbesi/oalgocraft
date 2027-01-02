# Elytra Slot: MC 26.4 port

- **Slug:** `elytraslot`
- **Upstream repository:** `https://github.com/illusivesoulworks/elytraslot`
- **Branch / commit:** `1.21.x` @ `270592e23e12c67bcdda6af140eec9d0fbfc8232`
- **Licence (LICENSE file at that commit):** `LGPL-3.0-or-later` (`LICENSE`, `COPYING`, `COPYING.LESSER`)
- **Mod id / version:** `elytraslot` / `10.0.1+26.4`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `curios [18.0.0-beta.1,)`, `caelus [8.0.0,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `elytraslot-neoforge-10.0.1+26.4.jar` (`48676` bytes, SHA-256 `bd4742e72f9a022fd1a0822c4d196bf16477c414a064457cfb42e398b3e0c3c9`)

## Changes

- Build & metadata:
  - Upgraded Gradle wrapper to `9.9.4`, ModDevGradle to `2.0.150`, Java toolchain to `25`, Minecraft to `26.4`, NeoForge to `26.4.0.32-beta`.
  - Built only `common` and `neoforge` (disabled `fabric` in `settings.gradle`, removed `fabric-loom`, removed Parchment and publishing plugins, removed parked `maven.octo-studios.com` and unused repos, and removed `exclusiveContent` blocking `minecraft-dependencies:26.4`).
  - Wired `curios` and `caelus` as property-driven `fileTree` compile-only dependencies (`-PmodsDir`, `-PportedLibsDir`, defaulting to `libs/`), avoiding hardcoded paths.
  - Updated `neoforge.mods.toml` (`loaderVersion = "[4,)"`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `curios [18.0.0-beta.1,)`, `caelus [8.0.0,)`).
  - Updated `pack.mcmeta` (`pack_format: 104`) and `elytraslot_integrations.mixins.json` (`compatibilityLevel: "JAVA_25"`, removed `refmap`).
- MC 26.4 & NeoForge 26.4 API updates:
  - Replaced `ResourceLocation` with `Identifier` in `CurioElytra`, `ElytraSlotNeoForgeMod`, `ElytraSlotNeoForgeClientMod`, `ElytraSlotLayer`, and `MinecraftCapesPlugin`.
  - `ElytraSlotLayer`: migrated `ElytraModel` to `net.minecraft.client.model.object.equipment.ElytraModel`, `PlayerRenderState` to `AvatarRenderState`, `PlayerSkin.elytraTexture()`/`capeTexture()` to `PlayerSkin.elytra()`/`cape()` `.texturePath()`, `RenderLayer.render(..., MultiBufferSource, ...)` to `RenderLayer.submit(..., SubmitNodeCollector, ...)`, and `EquipmentLayerRenderer.renderLayers` to pass `renderState`, `submitNodeCollector`, `renderState.outlineColor`, and `0` (matching vanilla `WingsLayer.submit`).
  - `ElytraSlotNeoForgeClientMod`: migrated `EntityType.ARMOR_STAND` to `EntityTypes.ARMOR_STAND`, `PlayerSkin.Model` to `PlayerModelType`, and `evt.getSkin(skin)` to `evt.getPlayerRenderer(skin)` (also registering the layer on `evt.getMannequinRenderer(skin)`).
  - `NeoForgeLoadingPlatform`: migrated `FMLLoader.getLoadingModList()` to `FMLLoader.getCurrentOrNull()` null-checked `.getLoadingModList()`.
  - `MinecraftCapesPlugin`: replaced the dead 1.21.4 CurseMaven compile-time dependency with cached reflection against `ExtendedPlayerRenderState` / `PlayerHandler` / `MinecraftCapesConfig` so optional MinecraftCapes support remains intact if a 26.4 build is installed.
  - `CustomCapeRenderLayerMixin`: updated `@Pseudo` WaveyCapes compat mixin signature from `render(..., MultiBufferSource, ..., PlayerRenderState, ...)` to `submit(..., SubmitNodeCollector, ..., AvatarRenderState, ...)` (gated by `IntegrationMixinPlugin` when `waveycapes` is loaded).
- Data JSONs: `data/elytraslot/curios/entities/elytraslot.json`, `data/elytraslot/curios/slots/back.json`, and `data/elytraslot/tags/item/elytra.json` already match Curios 26.4 (`curios/entities`, `curios/slots`) and MC 26.4 (`tags/item`).

## Removed or degraded

- None known for core Curios + Caelus elytra slot functionality.
- Optional third-party integrations (`minecraftcapes`, `waveycapes`) are not installed in this pack; their hooks are preserved cleanly via reflection and `@Pseudo` gated mixin, respectively, but are unverified against any future 26.4 releases of those mods.

## Build and checks

- Built with `gradlew.bat :neoforge:jar --no-daemon` against `Curios-Suite-26.4.jar` and `caelus-neoforge-8.0.1+26.4.jar` (`BUILD SUCCESSFUL`).
- `check_jar.py`: `OK` (`18 classes, max major 69, 55 entries`, `0` OpenGL/GLFW/`GlStateManager`/Fabric references, valid JSON and `neoforge.mods.toml`).
- `changes.patch.txt`: `git apply --reverse --check` passed (UTF-8 no BOM, LF, no binaries, no local paths).
- Not tested in game.
