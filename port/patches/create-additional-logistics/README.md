# Create: Additional Logistics (`createadditionallogistics`) — MC 26.4 Port

- **JAR**: `i:\Desktop\oalgo 25.12.2026\out\jars\createadditionallogistics-1.4.5-mc26.4.jar`
- **Size**: `967,002` bytes
- **SHA-256**: `25590654345CD25911E9BB516D10F97B78975D1F5E81925B9ADD6CD44470B61E`
- **Mod Metadata**: `modId=createadditionallogistics`, `version=1.4.5-mc26.4`, `displayName=Create: Additional Logistics`, `authors=Khloe Leclair`
- **Target Stack**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`) / CC:Tweaked (`CC-Suite-26.4.jar`) / Java `25` (`--release 25`, bytecode major `69`) / Vulkan
- **Verification**:
  ```
  [PASS] createadditionallogistics-1.4.5-mc26.4.jar: 216 classes, max_major=69, errors=0, warnings=0
  [LINK] check_jar_links.py rc=0:
    216 changed classes, 0 new problems
  SUMMARY: jars=1 errors=0 warnings=0
  ```

## Key Changes
- See [changes.patch.txt](file:///i:/Desktop/oalgo%2025.12.2026/out/patches/create-additional-logistics/changes.patch.txt) for the full file-by-file breakdown.
- Fixed real mod metadata in `gradle.properties` and `META-INF/neoforge.mods.toml`.
- Compiled with `CC-Suite-26.4.jar` wired (all CC:Tweaked peripherals & Lua objects preserved and migrated to MC 26.4 `DetailRegistry`, `ResourceHandler`, `identifier()`).
- Audited all 23 mixins (13 common + 10 client, `JAVA_25`): retargeted `MixinGlob` to `net.createmod.catnip.api.data.Glob` with explicit `(Ljava/lang/String;)Ljava/lang/String;` descriptor; replaced interface `@Overwrite` in `MixinVisualizationManager` with `@Inject` on `FlwApiLinkImpl#supportsVisualization`; updated `MixinShoppingListItem` (`TooltipDisplay`, `Consumer<Component>`, `Couple`) and `MixinTableClothOverlayRenderer` (`Couple`); updated `MixinFactoryPanelBehaviour` (`getCompoundOrEmpty`, `getIntOr`, `Math.clamp`) and `MixinFactoryPanelScreen` (`CreateAbstractSimiScreen`, `GuiGraphicsExtractor.text`).
- Removed dead `MultiBufferSource$BufferSource` entries from `META-INF/accesstransformer.cfg`.
- Hardened server safety: guarded `CALPartialModels.register()` behind `FMLEnvironment.getDist() == Dist.CLIENT`; moved client packet handlers into `CALClientPackets`; extracted `CustomSeatEntityRenderer` out of `CustomSeatEntity`; removed client `RecipesUpdatedEvent` registration on common `NeoForge.EVENT_BUS`.
- Rewrote `BlockPreviewWidget` as a Vulkan-safe 2D 6-face interactive net selector (`GuiGraphicsExtractor`, SDL3 1-based mouse buttons). Zero OpenGL/GLFW/GlStateManager.
- Resources checked: `pack.mcmeta` (`[104,0]..[129,0]`), 157 `items/*.json`, flattened recipes, `"recipes": [...]` advancement triggers, zero BOM, zero plural data dirs.

## Caveats
- `BlockPreviewWidget` renders a 2D 6-face interactive cross-net selector instead of the legacy 1.21 GL 3D block preview (all face clicking/toggling semantics preserved).
- `CashRegisterScreen` drops the legacy `GuiGameElement` 3D isometric icon render.
- `server.getProfileCache()` was removed in MC 26.4, so `OpenSalesLedgerScreen` sends an empty player name map and `LuaSaleObject#getPlayer` returns UUID string for both `id` and `name`.
- `RecipeHelper#safeGetRecipesFor` queries `ServerLevel#recipeAccess().recipeMap()` (returns empty on client); cache invalidation event (`RecipesUpdatedEvent`) is no longer registered on common `NeoForge.EVENT_BUS`.
- Dead WIP `common/content/kinetics/verticalBelt/**` (commented out upstream) and offline `common/datagen/**` (all assets/data already staged) are excluded from compilation in `build.gradle`.
- `LowEntityKineticBlockEntityRenderer` uses the passed block light value for shaft openings rather than the removed `LevelRenderer.getLightColor(level, pos.relative(dir))`.
- `CALMods.isLoaded()` triggers 1 expected javac deprecation warning for `LoadingModList.get()`.
