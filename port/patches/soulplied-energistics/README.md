# soulplied-energistics — MC 26.4 Port

- **Mod ID**: `soulplied_energistics`
- **Version**: `26.4-1.0.3`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69)
- **Dependencies**: `AE2-Suite-26.4.jar`, `Titanium-Suite-26.4.jar`, `industrial-foregoing-souls-26.4-1.10.7.jar`

## Changes
- `SoulAEKeyType`: `ResourceLocation` -> `Identifier`, added `loadKeyFromTag(ValueInput)` returning `SoulKey.INSTANCE`.
- `SoulKey`: `ResourceLocation` -> `Identifier`, replaced `toTag(HolderLookup.Provider)` with `toTag(ValueOutput)` using `output.store(MAP_CODEC, this)`.
- `InterfaceSoulCap`: Replaced removed `IFluidHandler.FluidAction` with `Actionable.MODULATE` / `Actionable.SIMULATE`.
- `SoulExternalStorageStrategy`: Added `instanceof SoulKey` guard on `insert`/`extract`/`isPreferredStorageFor`, clamped amount to `int`, skipped zero-amount stacks in `getAvailableStacks`.
- `ClientAppliedHelper` & `SoulKeyRenderHandler`: Migrated from removed `appeng.api.client.AEKeyRenderHandler` to `appeng.client.api.AEKeyRenderer<SoulKey, RenderState>` and `appeng.client.api.AEKeyRendering`. Migrated `drawInGui` from `GuiGraphics` + `RenderSystem.setShaderColor` + `PoseStack` to `GuiGraphicsExtractor` + `GuiPipeline.TEXTURED` + `ARGB.colorFromFloat` + `Matrix3x2fStack`. Added `level == null` guard, `level.getRandom()`, and particle cache reset if world time goes backwards.
- `SoulpliedEnergistics`: Removed `bus = EventBusSubscriber.Bus.MOD` (auto-inferred in NeoForge 26.4).
- Removed unused imports in `AppliedHelper`, `SoulContainerStrategy`, `InterfaceSoulCap`.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`) and added `pack.mcmeta` (`pack_format: 104, min_format: 84, max_format: 129`).
- Removed empty `soulplied_energistics.mixins.json` (0 mixins, stale refmap).
