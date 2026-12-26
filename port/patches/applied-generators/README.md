# applied-generators (0.3.4+26.1.2 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `appgen`
- **Version**: `0.3.4+26.4`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/applied-generators/repo` (`branch main@cafbe2c`)
- **Output JAR**: `out/jars/applied-generators-26.4-0.3.4.jar`
- **Dependencies**: `ae2 >= 26.4.0-homebaked`, `appflux >= 26.4-1.0.0-neoforge`, `glodium >= 26.4-1.2-neoforge` (`AE2-Suite-26.4.jar`), `jei` (optional)
- **Self-check**: `PASS` — 141 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- Removed optional `xmod/rei/` package (live pack uses `JEI-Suite-26.4`) and obsolete `datagen/` package after syncing all 184 pre-generated resource/data files from the release JAR.
- Fixed all **43** `minecraft:recipe_unlocked` advancements (`"recipe": "..."` -> `"recipes": ["..."]`).
- `ClientRegistryHandler` & `AppliedGenerators`: migrated `RegisterMenuScreensEvent` and `EntityRenderersEvent.RegisterRenderers` to `DependentDeferredRegister.createMenuScreens` / `createBlockEntityRenderers` using lazy `DeferredHolder.create(...)` keys.
- `PatternBufferScreen`: replaced raw `MIDDLE_BUTTON == 2` check with SDL3 `event.buttonInfo().isMiddleMouse()`.
- `AGIconButton`, `EPPButton`, `OutputButton`, `SubProgressBar`, `AlertWidget`, `FluxGeneratorScreen`: migrated to 1-arg MC 26.4 `extractContents` / `extractWidgetRenderState` / `extractRenderState`.
- `AGSettingToggleButton`: `Minecraft.getInstance().screen` -> `Minecraft.getInstance().gui.screen()`.
- `GenesisSynthesizerScreen` & `SmelterScreen`: `powerAlert.visible = ...` -> `powerAlert.setVisible(...)`.
- `EmberClusterBlock` & `BuddingEmberBlock`: `SoundType` -> `BlockSoundSets`, `Fluids.WATER.getSource(false)` -> `getSource()`, `PushReaction.DESTROY` -> `PushReaction.POPPED`.
- `PatternBufferBlockEntity`: `getUpdateTag(HolderLookup.Provider)` -> `getUpdateTag(HolderGetter.Provider)`.
- `appgen.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed stale refmap.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
