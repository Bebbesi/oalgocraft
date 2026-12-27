# `farmerspizzeria` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `farmerspizzeria`
- **Version**: `1.3.0-mc26.4`
- **JAR**: `farmerspizzeria-1.3.0-mc26.4.jar` (`417098` B, SHA-256 `CB2047B89C7D93A5EFDFF788F434986795EC0997880D4BDB31004109655F2C99`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Farmer's Pizzeria (`farmerspizzeria`) 1.3.0 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: Modrinth `farmerspizzeria-1.3.0-neoforge-1.21.1.jar` (1.21.1 NeoForge)
- **Output JAR**: `out/jars_r4/farmerspizzeria-1.3.0-mc26.4.jar` (418,436 B, 94 classes, `max_major=69`)
- **SHA-256**: `612B8432D90A884E20D64EF0BF6ECDE7EDED38385BC14E49E8C177A747DDD917`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`), Native Vulkan
- **Verification**: `verify_jar.py --skip-links`: `PASS (94 classes, max_major=69, errors=0, warnings=0)`; `0` GL/GLFW/`GlStateManager`, `bad_png=0`, `non_mod4_atlas=0` (logo only), `oob_uv=0`, `bad_json=0`, `missing_item_defs=0`, `en_us.json` 61 keys / 0 missing.

## Changes
- **Java / API**: Cleaned `FarmerspizzeriaMod` (removed unused networking, kept scoped server tick work queue); migrated `DorbluCheeseFluid` & `TomatoSauceFluid` to NeoForge 26.4 `BaseFlowingFluid(Fluid.Properties, Supplier<LiquidBlock>)` and removed obsolete `FluidType` / legacy `RenderSystem.setShaderFogShape` & `ItemBlockRenderTypes` client classes; migrated all 37 blocks to `Block(Properties)` / `LiquidBlock` (`BlockSoundSets`, `PushReaction.POPPED`, 8-arg `updateShape`, 1-arg `propagatesSkylightDown`, 7-arg `onDestroyedByPlayer`, `public wasExploded(ServerLevel, ...)`, removed `shouldDisplayFluidOverlay` & `Block.appendHoverText`); migrated `FarmerspizzeriaModBlockEntities` to `new BlockEntityType<>(supplier, block)`; migrated `PizzaCompilingRecipe` to `ItemStackTemplate` + record `RecipeSerializer` + `PlacementInfo.NOT_PLACEABLE` + `RecipeBookCategories.CRAFTING_MISC`; migrated JEI plugin & `PizzaCompilingRecipeCategory` to JEI 32.4 (`IRecipeType`, `GuiGraphicsExtractor`, `Identifier`); optimized `PizzaCompilingProcedureProcedure` to single `ServerLevel.getServer().getRecipeManager().recipeMap().byType(...)` lookup with zero client imports; scoped all `@EventBusSubscriber(modid = "farmerspizzeria")`; `MobEffects.MOVEMENT_SPEED` -> `SPEED`, `CONFUSION` -> `NAUSEA`, `getDoubleOr`, `BuiltInRegistries.*.getValue(...)`, `SwingAnimation.DEFAULT`, `Prediction.SERVER_ONLY`, `GameProfile.id()`.
- **Metadata / Data / Assets**: Marked `brewinandchewin` dependency `optional` in `neoforge.mods.toml` (not installed in live pack) and gated `brewinandchewin` / `nomansland` / `create` recipes with `neoforge:mod_loaded`; deleted empty 0-byte `data/brewinandchewin/recipe/pizza.json`; added 3 `brewinandchewin` tooltip translation keys to `en_us.json`; moved `worldgen/configured_feature/` -> `worldgen/feature/` and converted legacy BlockState; fixed 1 `recipe_unlocked` advancement trigger; flattened 85 recipes; added 45 `assets/farmerspizzeria/items/*.json` definitions; `pack.mcmeta` `[104,0]..[129,0]`.
