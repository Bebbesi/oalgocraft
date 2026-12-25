# betterarcheology (Better Archeology) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/Pandarix/BetterArcheology-MultiLoaded`
- **Branch / Starting commit:** `26.3.x` @ `f73d8d36a1`
- **License:** MIT (code), All Rights Reserved (art: textures, models, sounds, structures) — **code-only PR (`changes.patch.txt` contains zero assets/structures)**
- **Mod ID / Version:** `betterarcheology` `26.4-1.3.9`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `architectury [20.0.0,)`, `resourcefulconfig [3.9.0,)` (optional: `curios`, `jei`, `rei`)
- **Artifact:** `betterarcheology-neoforge-26.4-1.3.9.jar` (3,105,907 bytes; `check_jar.py`: 106 classes, max major 69, 1000 entries -> `OK`)
- **Tested in game:** No (compiled and verified with `check_jar.py` only)
- **Removed or reduced features:**
  - `ArmadilloBrushingMixin` (annotated `@PlatformOnly(PlatformOnly.FABRIC)`) is excluded from the NeoForge build and `betterarcheology.mixins.json`; NeoForge 26.4 natively checks `ItemStack.canPerformAction(ItemAbilities.BRUSH_BRUSH)` in `Armadillo.mobInteract`.
  - Dispenser behavior for modded brushes is migrated to `ModifyDefaultComponentsEvent` copying `Items.BRUSH`'s `DataComponents.DISPENSE_BEHAVIOR` if present (logs a warning if `minecraft:brush` has none in the component map at that lifecycle point).

## Changes
- Build & metadata (`settings.gradle`, `build.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`, `neoforge/build.gradle`, `neoforge/src/main/resources/META-INF/neoforge.mods.toml`, `neoforge/src/main/resources/META-INF/accesstransformer.cfg`):
  - Upgraded Gradle wrapper `9.5.1` -> `9.9.4`, switched `:neoforge` from Architectury Loom (`dev.architectury.loom-no-remap`) to `net.neoforged.moddev` `2.0.150` targeting MC `26.4` / NeoForge `26.4.0.32-beta` / Java `25`, compiling `../common/src/main/{java,resources}` directly (excluding `ArmadilloBrushingMixin.java` and `betterarcheology.accessWidener`).
  - Pass `-PpackModsDir=<path>` (or env `OALGO_MODS_DIR`) to resolve `SharedLibs-Suite-26.4.jar`, `AdAstra-Suite-26.4.jar`, `Curios-Suite-26.4.jar`, and `JEI-Suite-26.4.jar`; REI API/NeoForge remain `compileOnly`.
  - Converted `betterarcheology.accessWidener` to `META-INF/accesstransformer.cfg`.
  - Updated `neoforge.mods.toml` ranges to `neoforge [26.4,)` and `minecraft [26.4,26.5)`.
- Platform & Mixins:
  - `Platform.java`: delegates the 3 `@ExpectPlatform` methods directly to `net.Pandarix.neoforge.PlatformImpl`.
  - `betterarcheology.mixins.json`: bumped `compatibilityLevel` to `JAVA_25`, removed Fabric-only `ArmadilloBrushingMixin`.
- MC / NeoForge 26.4 API migrations:
  - `BANeoClient.java`: migrated block entity renderers, entity renderer, and menu screens to `RegisterEvent` over `ClientRegistries.{BLOCK_ENTITY_RENDERER, ENTITY_RENDERER, MENU_SCREEN}`.
  - `BANeo.java` & `ModItems.java`: replaced `DispenserBlock.DISPENSER_REGISTRY` / `DispenseItemBehavior` with `ModifyDefaultComponentsEvent` and `DataComponents.DISPENSE_BEHAVIOR`.
  - `ModBlocks.java`: migrated `SoundType.*` -> `BlockSoundSets.*` (`AMETHYST` -> `AMETHYST_BLOCK`) and updated `BlockSetType`/`WoodType` constructors (removed `register(...)`).
  - `RadianceTotemBlockEntity.java`: `SoundEvents.AMETHYST_BLOCK_HIT` -> `SoundEvents.AMETHYST_BLOCK.hitSound().map(Holder::value).orElse(SoundEvents.AMETHYST_BLOCK_CHIME)`.
  - `GuardianFossilBlock.java`, `GuardianFossilBodyBlock.java`, `GuardianFossilHeadBlock.java`, `RadianceTotemBlock.java`: `Fluids.WATER.getSource(false)` -> `Fluids.WATER.getSource()`.
  - `ArcheologyTableBlockEntity.java`, `VillagerFossilBlockEntity.java`: `getUpdateTag(HolderLookup.Provider)` -> `getUpdateTag(HolderGetter.Provider)`.
  - `BAAbstractContainerMenu.java`, `FossilInventoryMenu.java`, `IdentifyingMenu.java`: passed `Slot.Section` values (`INVENTORY`, `HOTBAR`, `CONTAINER`, `INPUT`, `SECOND_INPUT`, `RESULT`) to `Slot` constructors.
  - `FossilInventoryScreen.java`, `IdentifyingScreen.java`: `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`, single-arg `extractContents(GuiGraphicsExtractor)`.
  - `ArcheologyStructures.java`: `new WorldGenerationContext(...)` -> `VerticalAnchor.Context.from(...)`.
- Data verification: audited all `data/betterarcheology/loot_table/**/*.json` files (0 missing `type` on `rolls`/`bonus_rolls`/`levels`, 0 legacy `functions`/`function` keys) and checked `recipe/` and `jukebox_song/` JSON format for 26.4 compatibility.
