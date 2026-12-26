# sophisticated-storage-create-integration (26.4 branch -> 26.4.0.32-beta NeoForge, Java 25)

- **Mod ID**: `sophisticatedstoragecreateintegration`
- **Version**: `0.1.17`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/sophisticated-storage-create-integration/repo` (`branch 26.4@25d1f80`)
- **Output JAR**: `out/jars/sophisticatedstoragecreateintegration-26.4-0.1.17.jar`
- **Dependencies**: `sophisticatedstorage >= 1.5.91` (`Sophisticated-Suite-26.4.jar`), `create >= 6.0.11` (`Create-Suite-26.4.jar`), `Registrate-MC26.4-1.6.0+nknown.jar` (compileOnly), `jei` (optional)
- **Self-check**: `PASS` — 53 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- Removed optional `compat/recipeviewers/rei/` package (live pack uses `JEI-Suite-26.4`).
- `MountedStorageContainerMenu` & `MountedStorageSettingsContainerMenu`: fixed JSpecify `@Nullable` placement on qualified type `MountedLinkedStorageMenuData.@Nullable Target`.
- `SophisticatedStorageSafeNbtWriter`: `woodStorageBlockEntity.getWoodTypeName()` -> `.getWoodType().map(WoodType::name)`.
- `MountedSophisticatedStorage`: replaced removed `WoodType.values()` stream with O(1) static `WOOD_TYPES` map (vanilla `OAK..BAMBOO`); `state.getSoundType().getPlaceSound()` -> `state.getSounds(player.level()).placeSound().map(Holder::value).orElse(SoundEvents.ITEM_FRAME_PLACE)`; migrated 4-arg `SophisticatedMenuProvider` to `IMenuProviderExtension#writeClientSideData`.
- `sophisticatedstoragecreateintegration.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed stale refmap.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
