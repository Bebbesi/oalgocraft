# Just Dire Things - MC 26.4 Port Notes

- **Mod ID:** `justdirethings`
- **Version:** `1.6.11` (ported from upstream `Direwolf20-MC/JustDireThings` `main` `26.1.2` branch @ `596d7800`, MIT license)
- **Target Runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` (`major <= 69`, `JAVA_25`) / native Vulkan (zero OpenGL / GLFW / `GlStateManager`)
- **Artifact:** `justdirethings-26.4.jar` (`2,819,883` bytes, `622` classes)
- **SHA-256:** `2f9e4426e86668fcec6f0ca454b7d8a1f4c40e68c12acb5743585241ca2e22fe`
- **MD5:** `7ba991d24d6da91c088cd42387f68e80`

## Key MC 26.4 Port Changes

1. **Fluids & Buckets:** Removed obsolete `FluidType` subclasses; unified all 11 fluids (`polymorphic`, `portal`, `unstable_portal`, `xp`, `time`, `unrefined_t2/3/4_fuel`, `refined_t2/3/4_fuel`) onto MC 26.4 `BaseFlowingFluid(Fluid.Properties, Supplier<LiquidBlock>)` with `IFluidExtension`, `IClientFluidExtensions`, and `RegisterFluidModelsEvent`. Kept `*_FLUID_FLOWING` fields in `JDTRegistration` as aliases to `*_FLUID_SOURCE` for addon binary compatibility. Updated `data/c/tags/fluid/experience.json` to remove the obsolete flowing fluid ID.
2. **Tools, Block Transformers & Fuels:** Migrated `BaseHoe`, `BaseAxe`, `BaseShovel` to `Item.Properties.{hoe,axe,shovel}` (`DataComponents.BLOCK_TRANSFORMER`), `BasePaxel` to `Registries.BLOCK_TRANSFORMER` (`BlockTransformers.AXE`/`SHOVEL` + `ItemAbilities.SHOVEL_DOUSE`), and `BaseHoe.useOn` to upgrade newly tilled farmland into `GooSoil_Tier1..4` (both single-block and Hammer AoE). Migrated all 9 custom fuels + dynamic `FuelCanister` to `DataComponents.COOKING_FUEL` (`FuelHelpers`) and removed obsolete `data/neoforge/data_maps/item/furnace_fuels.json`.
3. **Vulkan / RenderPearl & Client UI:** Migrated `OurRenderTypes`, `DireRenderTypes`, `RainbowFluidSpriteContents`, `RainbowFluidAnimationState`, `RenderHelpers`, `RenderLevelLast`, `ThingFinder`, `MiscRenders`, `RenderHighlight`, `GooBlockRender_Base`, `AlwaysVisibleParticle`, and `portal_entity.{vsh,fsh}` to MC 26.4 `RenderPipelines`, `RenderPass.draw(6, 1, 0, 0)`, `SubmitCustomGeometryEvent` / `SubmitNodeCollector`, and Vulkan-compatible GLSL (`GL_ARB_separate_shader_objects`, explicit `layout(location)`). Removed `org.lwjgl.glfw.GLFW` references in favor of `InputConstants`. Updated `ClientSetup` to `DependentDeferredRegister` / `ClientRegistries` / `RegisterHudLayersEvent`. Updated all screens and widgets to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, and `Slot.Section`; kept legacy 3/4-arg hooks on `BaseScreen` for addon compatibility.
4. **Mixins, ATs & Dedicated-Server Safety:** Updated `mixins.justdirethings.json` to `JAVA_25`, moved interface-mixin logic from `CollisionMixin` into `PhaseCollisionHelper` (zero lambdas / zero `<init>` field initializers across all 4 mixins), updated `FurnaceFuelRemainderMixin` (`consumeFuel`) and `LightTextureMixin` (`LightmapRenderStateExtractor.extract` -> `GameRenderer.nightVisionScale`), updated `META-INF/accesstransformer.cfg` (15/15 verified against MC 26.4) and declared `[[accessTransformers]]` in `neoforge.mods.toml`. Isolated client-only `RecipesReceivedEvent` into `JEIRecipeSync$ClientEvents` (`Dist.CLIENT`) and moved `EntityEvents.clearCache()` there so dedicated servers load zero client classes.
5. **Data Schema Migration:** Migrated all 57 block loot tables to MC 26.4 `LootPool.CODEC` (`rolls: 1`, `condition`, `modifier`, integer `uniform` bounds, `minecraft:tool/can_silk_touch`) and all 392 recipe advancements (`recipe` -> `recipes` under `minecraft:recipe_unlocked`).

## Verification

- `verify_patched_jar.py`: **PASS** (`classes=622`, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`)
- `javap -v -p`: **622/622 PASS** (`min_major=69`, `max_major=69`, `0` `@Overwrite`, `0` Mixin `<init>` `putfield`, `0` client refs in server entrypoints/events)
- `META-INF/accesstransformer.cfg`: **15/15** MC 26.4 targets verified
- Mixin targets & `@At(INVOKE)` hooks: **8/8** MC 26.4 targets verified
- Temurin 25 `-Xverify:all -XX:AOTMode=off` classlink (vs MC 26.4 + NeoForge `26.4.0.32-beta` + live parent suites): **622/622 OK** (`verifyErr=0`, `fmtErr=0`, `ncdfe=0`, `other=0`)
- JSON audit: **1,776/1,776** valid JSONs (`0` `.cache/` files)
