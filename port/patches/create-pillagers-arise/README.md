# create-pillagers-arise — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_pillagers_arise NeoForge 1.21.1-132.36.jar`
- **Output JAR**: `create_pillagers_arise-132.36-mc26.4.jar`
- **SHA-256**: `fe965de9d0404b872b9398ac9557ee6c0f4cfddfb27773d23d811c40e72c67c1`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated 7 Java classes: `ResourceLocation` -> `Identifier`, `ModConfig.Type.COMMON` -> `ModConfig.Type.LOCAL`, dynamic pack `pack.mcmeta` format updated to `129` (`min_format`/`max_format: [129,0]`).
- Length-preserving NBT patcher renamed 491 `minecraft:generic.*` attributes across structure `.nbt` files.
- Fixed 0 JSON files and 0 advancements.
- Updated `pack.mcmeta` (`[104,0]..[129,0]`) and `META-INF/neoforge.mods.toml`. Compiled with `--release 25`.
