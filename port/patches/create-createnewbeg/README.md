# create-createnewbeg — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `createnewbeg-0.1.0-1.21.1.jar`
- **Output JAR**: `createnewbeg-0.1.0-mc26.4.jar`
- **SHA-256**: `231100b340e42da0c6fceb6ff4cd501dafe1340d286df70ec3b016432cd27ac9`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Removed deprecated `bus = EventBusSubscriber.Bus.MOD` from `CreateNewBeg.ClientModEvents`.
- Migrated `VillageAddition` to MC 26.4: `ResourceLocation` -> `Identifier`, `registryAccess().registry(...)` -> `lookup(...)`, `registry.get(...)` -> `getValue(...)`, `getHolderOrThrow(...)` -> `getOrThrow(...)`, and reflection on `StructureTemplatePool.{templates,rawTemplates}` (replacing 1.21.1 SRG access transformer).
- Stripped `//` comments from 8 worldgen JSON files for strict JSON validity.
- Neutralized invalid `Properties.QueueAssembly: true` blockstate rule in `processor_list/start_windmill.json` (not a blockstate property on `create:windmill_bearing`).
- Migrated `minecraft:set_nbt` -> `minecraft:set_components` (`minecraft:custom_data`) in `loot_table/chests/schematics.json`.
- Updated `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`[104,0]..[129,0]`). Recompiled with `--release 25`.
