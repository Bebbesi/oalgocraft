# kubejs-mekanism (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

- **Source**: `kubejs-mekanism-neoforge-2101.1.7-build.18.jar` (1.21.1 NeoForge, decompiled)
- **Output**: `out/jars/kubejs_mekanism-26.4.0-1.7.18.jar`
- **Mod ID**: `kubejs_mekanism`
- **Dependencies**: `kubejs` (`KubeJS-Suite-26.4.jar`), `mekanism` 10.8 (`Mekanism-Suite-26.4.jar`)
- **Verification**: `verify_jar.py` PASS — 17 classes, `max_major=69`, 0 errors, 0 warnings, 0 new link problems.

## Changes
- Retargeted build to Gradle 9.9.4 + ModDevGradle 2.0.150 + NeoForge 26.4.0.32-beta + Java 25 (`--release 25`).
- Migrated `ResourceLocation` -> `Identifier`.
- Updated for **Mekanism 10.8.0** datapack chemical registry:
  - `MekanismAPI.CHEMICAL_REGISTRY_NAME` / `CHEMICAL_REGISTRY` -> `MekanismRegistries.Keys.CHEMICAL` resolved dynamically via `RegistryAccessContainer`.
  - `Chemical` is now an interface: `KubeChemicalBuilder` builds `BasicChemical` via `BasicChemical.Builder` (added `lightLevel`, `colorRepresentation`).
  - `Chemical.HOLDER_CODEC` -> `ChemicalSerializationHelper.REFERENCE_CODEC`.
  - `ChemicalStack` / `ChemicalStackIngredient`: `long` amounts -> `int` amounts with overflow validation (`ChemicalStackIngredient.of(ing, int)`).
  - `TagChemicalIngredient` / `EmptyChemicalIngredient` -> `SimpleChemicalIngredient(HolderSet<Chemical>)` / empty `CompoundChemicalIngredient` + `IntersectionChemicalIngredient` + `DifferenceChemicalIngredient`.
  - `ChemicalIngredient.getChemicalHolders()` -> `chemicals()`.
  - Removed obsolete `IMekanismDataMapTypes.chemicalSolidTag()`.
  - Updated `ChemicalFuel(int maxBurnPerTick, int energyPerTick)`.
- Updated for **KubeJS 26.4**:
  - `RecipeComponentType` is now an interface keyed by `ResourceKey<RecipeComponentType<?>>`; switched registration to `RecipeComponentTypeRegistry.unit(...)`.
  - Replaced manual `Field` reflection in `registerDataComponentTypeDescriptions` with `registry.scanClass(MekanismDataComponents.class)`.
  - Preserved all 44 `data/mekanism*/kubejs/recipe_schema/*.json`, `kubejs.plugins.txt`, `kubejs.classfilter.txt`.
- Hot-path Java 25 optimizations: replaced `Stream.builder()`/`Collectors.joining()` in `tryWrapIngredient` and `.stream().anyMatch()` in recipe component matchers with indexed loops; replaced `String.formatted(...)` with direct string concatenation on error paths.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`) and `pack.mcmeta` (`min_format: 104, max_format: 129`).
