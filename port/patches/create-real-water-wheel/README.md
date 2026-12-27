# create-real-water-wheel — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_real_water_wheel-1.2-neoforge-1.21.1.jar`
- **Output JAR**: `create_real_water_wheel-1.2-mc26.4.jar`
- **SHA-256**: `819672cb067688f110d9cab702776d595644c4a00e0a6f2a9494f301d5b179ce`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated `CalculatekyneticstressProcedure` from `ResourceLocation.parse` / `BuiltInRegistries.BLOCK.get` to `Identifier.parse` / `BuiltInRegistries.BLOCK.getValue`.
- Verified `KyneticbonusMixin` target `KineticBlockEntity.calculateAddedStressCapacity()F` and `protected float speed` match Create 6.0.11 in `Create-Suite-26.4.jar`.
- Updated `create_real_water_wheel.mixins.json` `compatibilityLevel` to `JAVA_25`.
- Fixed duplicate `create` dependency entry in `META-INF/neoforge.mods.toml`, updated version ranges for 26.4, updated `pack.mcmeta` (`[104,0]..[129,0]`), and recompiled with `--release 25`.
