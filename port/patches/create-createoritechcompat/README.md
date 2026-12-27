# create-createoritechcompat — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `createoritechcompat-1.20.1-1.0.jar`
- **Output JAR**: `createoritechcompat-1.0-mc26.4.jar`
- **SHA-256**: `16d62f1d135f92c479b988c79417d5d5e81d06e8549e527a2cfdc9a4519e8445`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Removed deprecated `bus = Bus.MOD` from `CreateOritechCompat.ClientModEvents`.
- Converted all 18 recipe JSONs under `data/createoritechcompat/recipe/` to MC 26.4 flat string ingredients (`"mod:item"`, `"#tag"`) and `{"id": ...}` result format.
- Confirmed `oritech-2.0.0-exp18.jar` and `Create-Suite-26.4.jar` are present in `C:\oalgo_v3_test\game\mods\`.
- Added `pack.mcmeta` (`[104,0]..[129,0]`), updated `META-INF/neoforge.mods.toml`, and recompiled with `--release 25`.
