# HZ Lib: MC 26.4 port

- **Slug:** `hzlib`
- **Upstream repository:** `https://github.com/heria-zone/hzlib`
- **Branch / commit:** `release (project folder `src/hzlib-1.21.1`)` @ `abdd02551c4fbc32fe43e992fa2d6428497f21b4`
- **Licence (LICENSE file at that commit):** conflicting: LGPL-3.0 and All Rights Reserved (`LICENSE` at this commit is the "GNU LESSER GENERAL PUBLIC LICENSE, Version 3, 29 June 2007"; `gradle.properties` at the same commit says `lib_license=All Rights Reserved`, which ends up in the mod metadata; Modrinth says LGPL-3.0-only)
- **Mod id / version:** `hzlib` / `1.0.0`
- **Dependencies:** geckolib `[5.6-alpha-1,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `hzlib-neoforge-26.4-1.0.0.jar`

## Changes

- Minecraft 26.4, NeoForge `26.4.0.32-beta`, GeckoLib `5.6-alpha-1` from its Maven repository. The Fabric and Forge modules are not included in the build. `interfaceinjections.json` shows the compiler the interfaces that GeckoLib adds by mixin.
- **API change, rendering:** GeckoLib 5 draws from a render state. `IInternalRenderLayer.render` is replaced by `addRenderData` and `submitRenderTask`; `NativeAnimation.headAnimation` takes `(BoneSnapshots, GeoRenderState, String)`. All six layer classes, bone visibility rules and head rotation are kept.
- **API change, assets:** mods that use this library must move GeckoLib files to `assets/<namespace>/geckolib/models` and `assets/<namespace>/geckolib/animations`. Old style ids (`geo/x.geo.json`) are converted by `NativeModel`.
- **API change, item models:** `ItemProperties` no longer exists. `InternalItems.registerModel` stores its predicate and the new property `hzlib:item_predicate` reads it. Mods that use this library must replace model `overrides` with an item definition that uses `range_dispatch`.
- **API change, items:** an item needs its id at construction. `InternalItems.register` with a `Block` now sets it. For the overload that takes a finished `Item`, the calling mod must set the id on `Item.Properties` itself.
- **API change, recipes:** results are `ItemStackTemplate`, ingredient lists are `List<Ingredient>`, subclasses implement `recipeSerializer()` instead of `getSerializer()`. New record `RecipeParts`. Codecs now write the real group and category.
- **API change:** `FoodFeature.getFoodIngredient()` and `getTemptingIngredient()` return `Optional<Ingredient>`, because an ingredient can no longer be empty.
- `NativeEntity` reads and writes the same data keys as before through `ValueInput`/`ValueOutput`; new helpers `getOwnerUUID()` and `isSwinging()`.
- NBT access, damage, entity type tags, day time, configuration paths and registries follow the 26.4 API.

## Removed or degraded

None known.

## Build and checks

- `build`: successful (the project has no tests).
- `check_jar.py`: OK. The mixin configurations are empty and there is no access transformer.
- Not tested in game.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
