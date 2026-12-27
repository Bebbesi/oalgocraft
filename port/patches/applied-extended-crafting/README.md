# applied-extended-crafting (26.1.2 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `applied_extended_crafting`
- **Version**: `1.2.0`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/applied-extended-crafting/repo` (`branch 26.1.2@2877264`)
- **Output JAR**: `out/jars/applied_extended_crafting-26.4-1.2.0.jar`
- **Dependencies**: `ae2 >= 26.4.0-homebaked` (`AE2-Suite-26.4.jar`), `extendedcrafting >= 8.0.0` (`Cucumber-Suite-26.4.jar`)
- **Self-check**: `PASS` — 55 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- `ClientModEvents`: migrated `RegisterMenuScreensEvent` and `EntityRenderersEvent.RegisterRenderers` to `DependentDeferredRegister.createMenuScreens` and `DependentDeferredRegister.createBlockEntityRenderers`.
- `CrafterCorePatternProviderScreen`, `EnderCrafterPatternProviderScreen`, `FluxCrafterPatternProviderScreen`: `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`; `isHovering(slot, x, y)` -> `isHovering(slot.x, slot.y, 16, 16, x, y)`.
- `applied_extended_crafting.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed stale refmap.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
- Converted all 7 recipe JSONs under `data/applied_extended_crafting/recipe/` from legacy `{"item": "..."}` objects to MC 26.4 flat string keys/ingredients.
