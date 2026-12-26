# Create: Solarpunk (`solarpunk` `2.2.1-mc26.4`) — MC 26.4 Port

Ported from `solarpunk-2.2.1-1.21.1.jar` and `sources/create-solar-punk/repo/` to:
- **Minecraft**: `26.4`
- **NeoForge**: `26.4.0.32-beta` (`loaderVersion = "[13,)"`)
- **Create**: `6.0.11` (`Create-Suite-26.4.jar` + `Registrate-MC26.4-1.6.0+nknown.jar` + `sable-companion-common-1.21.1-1.6.0.jar`)
- **JEI**: `32.4.0.8` (`JEI-Suite-26.4.jar`)
- **GeckoLib**: `5.6-alpha-1` (`GeckoLib-Suite-26.4.jar`, `com.geckolib.*`)
- **Java / Bytecode**: JDK 25 (`--release 25`, class major `69`)
- **Renderer**: Native Vulkan (zero OpenGL / GLFW / `GlStateManager` / `RenderSystem`)
- **Mixins**: None (zero mixin configs shipped)
- **Bundled dependency**: `net.succ.offbyonelib` (50 non-datagen classes extracted from `META-INF/jarjar/net.succ.offbyonelib-1.21.1-1.0.0.jar`, ported to MC 26.4 and compiled directly into the JAR without `@Mod("offbyonelib")`; `SelectShapePayload` registered from `SolarPunk` constructor).

## Caveats / Follow-ups
1. **Create: New Age soft compat**: `NewAgeHeatBatteryBlockEntity` was removed because `create_new_age` is absent from the MC 26.4 suite; `NewAgeHeat` is stubbed with `LOADED = false`.
2. **Dispenser headwear easter egg**: `HeadwearDispenseBehavior` was removed because MC 26.4 switched dispenser behaviors to data-driven `DispenseBehavior` registries.
3. **JEI server recipe lookup**: `SolarPunkJeiPlugin` reads recipes from `Minecraft.getInstance().getSingleplayerServer().getRecipeManager().recipeMap()` when in singleplayer (falls back to static display-only entries when connected to a dedicated server).
4. **Item model definitions for shape/tint overrides**: 387 `assets/solarpunk/items/*.json` files were generated; `kinetic_sprinkler.json` uses `minecraft:special` with `geckolib:geckolib`. Five override items (`particle_accelerator_pipe`, `{andesite,brass,copper,iron}_filigree_railing`) and tinted items (`rammed_earth*`, `garden_light`) currently use their base `minecraft:model` definition (`ItemProperties` and `RegisterColorHandlersEvent.Item` were removed in MC 26.4).
5. **Server-side safety**: `FusionReactorCoreBlockEntity#tickAudio()` is annotated `@OnlyIn(Dist.CLIENT)` (stripped on dedicated servers) and guarded by `PlatformHelper.INSTANCE.executeOnClientOnly(...)`; all other common/registry classes have zero `net.minecraft.client.*` references.
6. **`FireboxBoilerBlockEntity#getBurnTime`**: uses `LootContextParamSets.CONTAINER_PROCESS` — verify required loot params during runtime QA.
7. **Sable compat**: `SableCompat` compiles against `sable-companion-common-1.21.1-1.6.0.jar` and is gated behind `ModList.get().isLoaded("sable")`.
