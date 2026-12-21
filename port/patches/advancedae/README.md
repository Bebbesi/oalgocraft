# Advanced AE (`advancedae`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream:** `https://github.com/pedroksl/AdvancedAE` (branch `main`, commit `5ad43ee1e5f7a8b9fe7a1eacfaebdd44b61b624c`)
- **License:** `LGPL-3.0-or-later`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, JDK `25`
- **Ported Version:** `26.4.0` (`mod_id = advanced_ae`)
- **Embedded Dependency:** `io.github.pedroksl:ae2addonlib:26.4.0` (ported from `https://github.com/pedroksl/ae2addonlib`, branch `main` commit `5b48a86deea7ebf50bf95166f7b74a24057c90ac`, `LGPL-3.0`, built & published to `mavenLocal()`, embedded via `jarJar` in `META-INF/jarjar/ae2addonlib-26.4.0.jar`)

## Build & Verification

- **Artifact:** `AdvancedAE-26.4.0.jar` (`4,683,552` bytes)
- **SHA-256:** `b110cbad79ab91bf69f1a78130ddebe695d078a6fe822c5c46631e54be5f8faa`
- **Embedded JiJ:** `META-INF/jarjar/ae2addonlib-26.4.0.jar` (`198,406` bytes, SHA-256 `58b2cd80d7c2ca721048696437c166390b6d02a55fbb0a4704713c0027fbfddb`)
- **Deep GL/Vulkan Bytecode Scan (incl. nested JiJ):** `0/0/0/0/0 GL11=0` (`371` total classes: `277` outer + `94` embedded `ae2addonlib`)
- **ASM `VerifyJars` (ASM 9.11):** `classes=277 methods=2261 fail=0` (outer) + `classes=94 methods=716 fail=0` (embedded `ae2addonlib`) = `371 classes / 2977 methods / fail=0`
- **Zip integrity:** `testzip=None`, `sigs=0`
- **Isolated Headless Server Boot (NeoForge `26.4.0.32-beta` + `AE2-Suite-26.4.jar` + `Mekanism-Suite-26.4.jar` + `guideme-26.4.1-alpha.jar` + `geckolib-neoforge-26.4-5.6-alpha-1.jar` + `Jade-mc26.4-NeoForge-26.4.1.jar` + `jei-26.4-neoforge-32.4.0.8.jar` + `mezz_config-26.4-neoforge-0.7.4-standalone.jar` + `curios-neoforge-18.0.0-beta.2+26.4.jar`):** PASS (`Done (0.573s)!`, `0` mod loading errors, `0` datapack/recipe/advancement errors, clean `/stop` `rc=0`)
- **Patch:** `changes.patch.txt` (UTF-8 no-BOM LF `CR=0 NUL=0`)

## Summary of Changes

1. **Build & Metadata (`build.gradle`, `gradle.properties`, `settings.gradle`, `src/main/neoforge.mods.toml`):**
   - Upgraded ModDevGradle to `2.0.150`, NeoForge to `26.4.0.32-beta`, Minecraft to `26.4`, and `ae2addonlib` to `26.4.0` (`jarJar` from `mavenLocal()`).
   - Configured compile-only local `libs/` resolution for MC 26.4 dependency jars (`AE2-Suite`, `ae2wtlib_api`, `guideme`, `geckolib`, `Jade`, `jei`, `mezz_config`, `curios`, `Mekanism-Suite`) without hardcoding host paths or re-embedding `ae2wtlib_api`.
   - Excluded `**/datagen/**` from `compileJava` (pre-generated resources in `src/generated/resources/` are packaged directly).
2. **Fluid & Config & Common API Migration (MC 26.4 / NF 26.4):**
   - Replaced removed `FluidType` / `IClientFluidTypeExtensions` with NeoForge 26.4 `Fluid.Properties` + `ExtendedFluidProperties`, `BaseFlowingFluid(Fluid.Properties, Supplier<? extends LiquidBlock>)`, `IClientFluidExtensions` (`RegisterClientExtensionsEvent.registerFluid`), and `RegisterFluidModelsEvent`.
   - Migrated `ModConfig.Type.COMMON` -> `ModConfig.Type.LOCAL` in `AAEConfig`.
   - Removed `org.lwjgl.glfw.GLFW` / client-only `InputConstants` references from common-side `AAEHotkeysRegistry` (replaced with plain integer keycode constants so dedicated servers load without `NoClassDefFoundError` and GL scan stays `0/0/0/0/0 GL11=0`).
   - Replaced empty `Identifier.withDefaultNamespace("")` armor repair tag in `AAEMaterials` with an explicit empty item tag `data/advanced_ae/tags/item/quantum_armor_repair.json` (`{"values": []}`) required by MC 26.4 `DataComponentInitializers`.
   - Migrated `Inventory.placeItemBackInInventory` / `Player.drop` to `Prediction.SERVER_ONLY`, `DisabledSlot` to `Slot.Section.EQUIPMENT`, `PushReaction.DESTROY` -> `PushReaction.POPPED`, `Entity.invulnerableTime = 0` -> `Entity.setInvulnerableTime(0)`, `Math.clamp`, and `AAEBlocks`/`AdvPatternProviderCapacityUpgradeItem` property copy helper.
3. **Client Registration, Screens & Rendering (MC 26.4 / Vulkan-Safe):**
   - Migrated `RegisterMenuScreensEvent`, `EntityRenderersEvent.RegisterRenderers`, `RegisterItemModelsEvent`, `RegisterColorHandlersEvent.ItemTintSources`, and `RegisterBlockStateModels` to `RegisterEvent` against `ClientRegistries.*` and `NeoForgeClientRegistries.Keys.BLOCK_STATE_MODEL_TYPE`.
   - Migrated screens/widgets to `GuiGraphicsExtractor`, `AbstractButton.extractContents`, `AbstractWidget.extractWidgetRenderState`, `AbstractWidget.isVisible()/setVisible(boolean)`, `GuiPipeline.{DEFAULT,TEXTURED}`, `Minecraft.getInstance().gui.screen()`, `AEBaseScreen.getSlotUnderMouse()`, `Sheets.translucentBlockItemSheet()`, and JEI 32.4 `ReactionChamberCategory`.
   - Replaced `RenderTypes.entityCutout(null)` / `RenderTypes.entityTranslucent(null)` in `QuantumComputerModel` with non-null `RenderTypes.cutoutMovingBlock()` / `RenderTypes.translucentMovingBlock()`, removed unused `"refmap": "mixins.aae.refmap.json"` from `mixins.aae.json`, and re-embedded fixed `ae2addonlib-26.4.0.jar` (`ae2addonlib:fluid_color`).
4. **Datapack Advancements (MC 26.4):**
   - Updated all 69 generated recipe advancements in `src/generated/resources/data/advanced_ae/advancement/recipes/misc/*.json` from `"recipe": "..."` to `"recipes": "..."` for MC 26.4's `minecraft:recipe_unlocked` trigger schema.
