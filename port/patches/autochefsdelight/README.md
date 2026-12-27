# `autochefsdelight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `autochefsdelight`
- **Version**: `26.4.1`
- **JAR**: `AutochefsDelight-neoforge-26.4-26.4.1.jar` (`25112` B, SHA-256 `23D9A94029F3FDEA62A914A123FE9EA74859697FE43982D7C6056BE3BCC19D3F`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# autochefsdelight (Autochef's Delight) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/Snownee/AutochefsDelight`
- **Branch / Starting commit:** `26.1-fabric` @ `2f85d5e`
- **Mod ID / Version:** `autochefsdelight` `26.4.1`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `farmersdelight`
- **Artifact:** `out/jars_r5/AutochefsDelight-neoforge-26.4-26.4.1.jar` (25,125 bytes; SHA-256 `E5806257C46B1534038DB471463E38AAC4CA0F929F841491E69DDC6929B63E7C`)
- **Verification:** `verify_jar.py`: `PASS` (`max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/`GlStateManager`, `check_jar_links.py`: `rc=0`, 0 new problems). No custom textures/models/items/recipes.
- **Tested in game:** No (compiled and verified with `verify_jar.py` only)

## Changes
- **Loader & Build (`build.gradle`, `settings.gradle`, `gradle.properties`, `META-INF/neoforge.mods.toml`, `pack.mcmeta`):**
  - Ported from Fabric Loom (`26.1-fabric`) to ModDevGradle `2.0.150` / Gradle `9.9.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`), compiling against `FarmersDelight-Suite-26.4.jar`.
  - Replaced `fabric.mod.json` with `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `farmersdelight`, `[[mixins]] config = "autochefsdelight.mixins.json"`).
  - Updated `pack.mcmeta` to MC 26.4 `min_format: 104`, `max_format: 129`.
- **NeoForge Farmer's Delight 26.4 & MC 26.4 API migrations:**
  - `AutochefsDelight.java`: annotated with `@Mod(AutochefsDelight.ID)`, added `ServerStoppedEvent` cache cleanup to prevent old-world `RegistryAccess$Frozen` leaks, adapted `CookingPotRecipe#getIngredients()` and `#getOutputContainer()` (`ItemStack`).
  - `DummyRecipeInput.java`: implemented `net.minecraft.world.item.crafting.RecipeInput` directly instead of Refabricated `RecipeWrapper`; removed `RecipeWrapperAccess` mixin.
  - `CookingPotBlockEntityMixin.java`: retargeted `cookingTick(Level, ...)`, `getMatchingRecipe(RecipeInput)`, `ItemStacksResourceHandler`, `getStack`/`setStack`, `CookingPotBlockEntity.toRecipeInput(...)`, and `@Local(ordinal = 0)`.
  - `CookingPotRecipeMixin.java`: retargeted `matches(RecipeInput, Level)` and `NonNullList<Ingredient> inputItems`.
  - `PreviewSlotOverlay.java`: migrated `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`.
  - `PreviewCookingPotMealSlot.java`: passed `wrapped.getSection()` to MC 26.4 5-arg `Slot` constructor.
