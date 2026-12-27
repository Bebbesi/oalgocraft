# appliedsoul — MC 26.4 Port

- **Mod ID**: `appliedsoul`
- **Version**: `26.4-build.1`
- **Base**: Upstream `26.1.2` branch (`sources/appliedsoul/repo`)
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69) / Vulkan
- **Dependencies**: `AE2-Suite-26.4.jar`, `Titanium-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, `industrial-foregoing-souls-26.4-1.10.7.jar`, `soulplied_energistics-26.4-1.0.3.jar`

## Changes
- `AppliedSoul`: Replaced removed `RegisterMenuScreensEvent` with `RegisterEvent` on `ClientRegistries.MENU_SCREEN` via `InitScreens.ScreenRegistrar` (matching AE2 26.4). Removed obsolete `addDataProvider` / `data.*` imports (all generated resources under `src/generated/resources` are retained and bundled).
- `SoulRenderTypes`: Replaced removed `RenderPipelines.DEBUG_FILLED_SNIPPET` / `LINES_SNIPPET` / `RegisterRenderPipelinesEvent` with `RenderTypes.debugFilledBox()` and `RenderTypes.linesTranslucentNoDepthWrite()`.
- `HighlightRendererEvent`: Replaced removed `ShapeRenderer.renderShape(...)` with an explicit 12-edge box outline emitter calling `.setNormal(pose, nx, ny, nz).setLineWidth(3.0f)` on every vertex (Vulkan `POSITION_COLOR_NORMAL_LINE_WIDTH` requirement).
- `SoulBroadcastBlockEntity`: Replaced removed `writeCollection` / `readList` on `RegistryFriendlyByteBuf` with explicit `writeVarInt`/`writeBlockPos` and `readVarInt`/`readBlockPos`.
- `AppSoulTypes`: Updated `IIngredientRenderer.getTooltip(...)` to the JEI 32.4 signature `(T, Item.TooltipContext, Player, TooltipFlag)`.
- `SoulCellItem`: Updated `Inventory.placeItemBackInInventory(stack)` -> `placeItemBackInInventory(stack, Prediction.SERVER_ONLY)`.
- Fixed all 15 `minecraft:recipe_unlocked` advancement JSONs under `src/generated/resources/data/appliedsoul/advancement/` from `"recipe": "..."` to `"recipes": ["..."]`.
- Excluded obsolete `net/yxiao233/appliedsoul/data/**` datagen classes from compilation.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`) and `pack.mcmeta` (`pack_format: 104, min_format: 84, max_format: 129`).
- Mixin config `appliedsoul.mixins.json` already uses `compatibilityLevel: "JAVA_25"` with no refmap.
