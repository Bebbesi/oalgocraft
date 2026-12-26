# veb-aws (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

- **Source JAR**: `VEB-1.1.11-1.20.1.jar`
- **Output JAR**: `out/jars/veb-aws-1.1.11-mc26.4.jar`
- **Mod IDs**: `auweschveb, auweschvebh, auweschvebm, auweschvebx`
- **Dependencies**: `mts` (`Immersive-Vehicles-26.4-24.0.0.jar`)

## Changes
- Recompiled `4` `ForgePackLoader` class(es) with Java 25 (`--release 25`, bytecode major 69) importing `net.neoforged.fml.common.Mod` instead of `net.minecraftforge.fml.common.Mod`.
- Replaced legacy `META-INF/mods.toml` with MC 26.4 `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`).
- Updated `pack.mcmeta` to `min_format: 104, max_format: 129`.
- Converted `data/*/recipe/*.json` to MC 26.4 string-form keys/ingredients: 0.
- Dropped obsolete legacy `recipes/` JSONs: 0.
- Converted legacy `.lang` files to `.json`: 2.
- Preserved all MTS `assets/*/packdefinition.json`, `jsondefs/`, `.obj`, `.png`, and `.ogg` assets (dynamically loaded by MTS 24.0.0 `PackParser` + `PackResourcePack`).
