# extremereactors2-createcompat — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `er2create` (`Extreme Reactors 2 - Create Compat`)
- **Version**: `1.0.4-mc26.4`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / ZeroCore/BigReactors (`ExtremeReactors-Suite-26.4.jar`) / Java 25 (`--release 25`, class major `69`) / Vulkan
- **Source**: Decompiled from real 1.21.1 NeoForge JAR `sources/extremereactors2-createcompat/jars_cf/ExtremeReactors2-CreateCompat-1.21.1-1.0.4.jar` via `toolchain/vineflower.jar` (NOT the stale 1.20.1 Forge `repo/`).

## Key Changes
1. **Registration & MC 26.4 API**:
   - `CreateContent.java`: `ResourceLocation` -> `Identifier`; `BlockEntityType.Builder.of(...).build(null)` -> `new BlockEntityType<>(...)`; `withTabsBefore(...)` -> `ResourceKey.create(Registries.CREATIVE_MODE_TAB, ...)`; updated `registerReactorBlock`/`registerTurbineBlock`/`registerEnergizerBlock` to call `partType.createBlock(variant, variant.getBlockProperties().setId(ResourceKey.create(Registries.BLOCK, id)))`; added `.setId(ResourceKey.create(Registries.ITEM, id))` to all 5 block items.
   - `TurbineDisplaySourceEntity.java`: `Mth.clamp(float, float, float)` -> `Math.clamp(float, float, float)`.
   - Stripped removed `@MethodsReturnNonnullByDefault` / `@ParametersAreNonnullByDefault` from `package-info.java`.
2. **Client Isolation & Model Events**:
   - `ClientInitializer.java`: `@EventBusSubscriber(modid = "er2create", value = Dist.CLIENT)` (removed obsolete `bus = Bus.MOD`); migrated `ModelEvent.RegisterAdditional` -> `ModelEvent.RegisterStandalone` matching `ICustomModelBuilder` in `ExtremeReactors-Suite-26.4.jar`.
3. **Resources**:
   - Extracted all 61 generated resources from the 1.21.1 NeoForge JAR; excluded obsolete `datagen/` classes.
   - Normalized `pack.mcmeta` (`[104,0]..[129,0]`), `neoforge.mods.toml` (`loaderVersion="[13,)"`, NF `[26.4.0-beta,)`, MC `[26.4,26.5)`, `zerocore`, `bigreactors`, `create`).
   - Flattened 7 recipes, converted 7 `minecraft:recipe_unlocked` advancements to `"recipes": [...]` arrays, generated 5 `assets/er2create/items/*.json`.
4. **Hygiene**:
   - Zero mixins, zero OpenGL/GLFW/`GlStateManager`, zero `ClientLevel` leaks.
