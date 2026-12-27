# create-ae2recipes — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_ae2recipes-0.2.1+1.21.1.jar`
- **Output JAR**: `create_ae2recipes-0.2.1-mc26.4.jar`
- **SHA-256**: `aee91776838c820f1adef9dafa4c0748eccc677e6ef1f04be51cfe8cb1c5be29`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated `ModItems` from `ITEMS.register(..., () -> new Item(new Properties()))` to `ITEMS.registerSimpleItem(...)` so MC 26.4 `Item.Properties.setId` is automatically populated.
- Added 16 MC 26.4 item model definitions under `assets/create_ae2recipes/items/*.json`.
- Converted all 82 recipe JSONs under `data/create_ae2recipes/recipe/` to MC 26.4 flat string ingredients (`"mod:item"`, `"#tag"`), Create 6.0.11 fluid ingredient format (`{"ingredient": "...", "amount": N}` and `neoforge:components` for potion fluid in `flawless_budding_quartz.json`), and integer `count` values.
- Updated `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`[104,0]..[129,0]`). Recompiled with `--release 25`.
