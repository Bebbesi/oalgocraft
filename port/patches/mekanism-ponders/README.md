# mekanism-ponders (MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan / Java 25)

- **Source**: `sources/mekanism-ponders/repo` (`1.0.4-1.21.1`)
- **Output**: `out/jars/mekanism_ponders-26.4.0-1.0.4.jar`
- **Mod ID**: `mekanism_ponders`
- **Dependencies**: `mekanism` 10.8 (`Mekanism-Suite-26.4.jar`), `ponder` (`Create-Suite-26.4.jar`), optional `mekanismgenerators`
- **Verification**: `verify_jar.py` PASS — 25 classes, `max_major=69`, 0 errors, 0 warnings, 0 new link problems.

## Changes
- Removed bundled 1.21.1 `META-INF/jarjar/{flywheel,ponder}` (uses live 26.4 Vulkan Flywheel & Ponder from `Create-Suite-26.4.jar`).
- Removed obsolete `datagen/` runtime package (all generated lang JSONs & 15 Ponder `.nbt` schematics retained).
- Updated **Ponder 26.4 / Catnip 26.4** packages: `PonderIndex`, `PonderPlugin`, `PonderSceneRegistrationHelper`, `PonderTagRegistrationHelper`, `SharedTextRegistrationHelper`, `PonderLevel`, `PonderPalette`, `SceneBuilder`, `ParticleEmitter`, `EmitParticlesInstruction`, `ScreenElement`, `Pointing`.
- Migrated `ResourceLocation` -> `Identifier`.
- Migrated `ChemicalPonderRender` to lazily resolve `ResourceKey<Chemical>` (`ChemicalIds.*`) via `MekanismRegistries.Keys.CHEMICAL` + `MekanismRenderer.getChemicalTexture(holder)` with ARGB `0xFF` alpha tint and safe placeholder fallback when no client level is active.
- Migrated `FluidPonderRender` to `FluidResource` + `GuiUtils.drawTiledSprite(GuiGraphicsExtractor, ...)` with ARGB `0xFF` alpha tint.
- Eliminated 8 obsolete 1.21.1 mixins (`AccessorAttributeStateActive` — `activeProperty` is now public; `AccessorMinecraft`, `AccessorPonderScene`, `InvokerMekanismTileEntityRenderer`, `InvokerPonderUI`, `MixinBoltRenderer`, `MixinRenderResizableCuboid`, `MixinRenderFluidTank` — Mekanism 10.8 now uses `Vec3 cameraPos` + `BlockEntityRenderState` + `SubmitNodeCollector`).
- Rewrote the 4 remaining mixins (`MixinRenderSPS`, `MixinRenderThermalEvaporationPlant`, `MixinRenderFusionReactor`, `MixinRenderIndustrialTurbine`) cleanly against Mekanism 10.8 `extractRenderState(...)`, moved ALL of them into `"client"` in `mekanism_ponders.mixins.json` (`compatibilityLevel: "JAVA_25"`, fixing the 1.21.1 dedicated-server crash bug where render mixins sat in `"mixins"`).
- Updated `SceneUtil`: removed `Ponder.RANDOM` / `Vector3f` `DustParticleOptions` -> MC 26.4 integer ARGB `DustParticleOptions(0xFFFF1100, 1.0F)`, hoisted `DustParticleOptions` & `ParticleEmitter` outside loop (zero per-coordinate allocs).
- Updated `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`min_format: 104, max_format: 129`).
