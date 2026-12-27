# kubejs-create — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `kubejs-create-neoforge-2101.3.1-build.18.jar`
- **Output JAR**: `kubejs_create-26.4-2101.3.1.jar`
- **SHA-256**: `6cc36ce0ca802359ecaede3f999e0758b8c7beba07eed3b742410c6ee2e5ff4f`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated `CreateRecipeComponents`, `ProcessingOutputRecipeComponent`, and `KubeJSCreatePlugin` to KubeJS 26.4 `RecipeComponentType.key(Identifier)` + `registry.unit(...)` + `EnumComponent.create(...)`.
- Removed `FluidIngredientStacksInvoker` mixin (MC 26.4 `FluidIngredient.fluids()` is public) and typed `TagsUpdatedEvent` listener in `SpecialFluidHandlerEvent`.
- Migrated `KubeCreateOutput` (`Math.clamp`), `BoilerHeaterHandlerEvent`/`SpecialSpoutHandlerEvent` (`(LevelKJS)`), and `ProcessingOutputRecipeComponent` (`(ItemStackKJS)`).
- Updated `kubejs_create.mixins.json` (`JAVA_25`), `pack.mcmeta` (`[104,0]..[129,0]`), `META-INF/neoforge.mods.toml`; converted 0 recipes.
