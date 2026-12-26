# create-ultimate-factory (1.21.1 NF -> 26.4 NeoForge, Java 25)

- **Mod ID**: `create_ultimate_factory`
- **Version**: `2.2.4`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/create-ultimate-factory/decompiled` (from `create_ultimate_factory-2.2.4-neoforge-1.21.1.jar` — **1.21.1 NeoForge**, NOT Fabric / `create-fly`)
- **Output JAR**: `out/jars/create_ultimate_factory-26.4-2.2.4.jar`
- **Dependencies**: `create >= 6.0.11` (`Create-Suite-26.4.jar`)
- **Self-check**: `PASS` — 3 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- Converted all 37 Create recipe JSONs under `data/create_ultimate_factory/recipe/` to MC 26.4 / Create 6.0.11 schema: flat string item/tag ingredients (`"mod:item"`, `"#tag"`), fluid ingredients (`{"type": "fluid_stack", "fluid": ..., "amount": ...}` -> `{"ingredient": ..., "amount": ...}`). Preserved all `neoforge:conditions` (`mod_loaded` / `not mod_loaded`) for `aeronautics`, `tfmg`, and `wstweaks` compat recipes.
- `CreateUltimateFactoryMod`: replaced removed `net.minecraft.util.Tuple` with a private `WorkItem` class holding primitive `int remaining` (eliminating `Integer` boxing), fixed `StreamCodec<? super RegistryFriendlyByteBuf, T>` capture for `playBidirectional`, and skipped empty `workQueue` allocation on server ticks.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.11,)`) and `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
