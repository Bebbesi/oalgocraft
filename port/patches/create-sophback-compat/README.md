# create-sophback-compat — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_sophback_compat-1.0.jar`
- **Output JAR**: `create_sophback_compat-1.0-mc26.4.jar`
- **SHA-256**: `aaa9eab2e1e70b8a2a50711a33e04b9db9254d057164e7821d183e9dee6be26d`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Codeless datapack mod (`modLoader="lowcodefml"`, `loaderVersion="[13,)"`).
- Converted all 57 Create milling recipes to MC 26.4 flat string ingredients and `{"id": ...}` results (fixed 0 JSON, 0 adv).
- Confirmed `sophisticatedbackpacks` (`Sophisticated-Suite-26.4.jar`) and `create` (`Create-Suite-26.4.jar`) are present.
- Added `pack.mcmeta` (`[104,0]..[129,0]`) and updated `META-INF/neoforge.mods.toml`.
