# create-energy-meter — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `Create_Energy_Meter_0.1.0.jar`
- **Output JAR**: `create_energy_meter-0.1.0-mc26.4.jar`
- **SHA-256**: `4a6f4604db40686eebe05ca68b45012f5f521efc09ea8cb35058c7c246a305d9`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated `ExampleMod` (`registerBlock`, `BlockEntityType<>(..., Set.of(...))`, `Capabilities.Energy.BLOCK`, `ModConfig.Type.LOCAL`).
- Migrated `IndustrialMotorMeterBlockEntity` to NeoForge 26.4 Transfer API (`EnergyHandler`, `Transaction.openRoot()`, `SnapshotJournal`) and `ValueInput`/`ValueOutput`.
- Migrated `IndustrialMotorMeterBlock` to `MenuProvider#writeClientSideData` (writing `BlockPos`) and `player.sendOverlayMessage`.
- Migrated `IndustrialMotorMeterScreen` to `GuiGraphicsExtractor` with explicit `0xFF` alpha colors (`0xFFFFFFFF`, `0xFF55FF55`) and SDL3 `MouseButtonEvent#isLeftMouse()`.
- Added `assets/industrial_motor_meter/items/industrial_motor_meter.json`, converted recipe JSON to flat strings, updated `pack.mcmeta` (`[104,0]..[129,0]`) and `META-INF/neoforge.mods.toml`. Compiled with `--release 25`.
