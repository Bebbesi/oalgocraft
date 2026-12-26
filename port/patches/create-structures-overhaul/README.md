# Create: Structures Overhaul (`create_structures_overhaul`) — MC 26.4 Port

- **Source**: `sources/create-structures-overhaul/jars/create_structures_overhaul-1.3.1-neoforge-1.21.1.jar`
- **Target**: Minecraft 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 / Java 25 (`--release 25`, bytecode major 69)
- **Output JAR**: `out/jars/create_structures_overhaul-1.3.1-mc26.4.jar`

## Summary of Changes
1. **Metadata & Pack Format**:
   - Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.0,)"`).
   - Updated `pack.mcmeta` (`min_format: 104, max_format: 129`).
   - Deleted leftover `dev.oalgocraft.port` from `port_template`.
2. **Java 25 / MC 26.4 Code Migration**:
   - Rebuilt `CreateStructuresOverhaulMod` (2 classes total: main `@Mod` class + private `NetworkMessage` record).
   - Replaced removed `net.minecraft.util.Tuple<Runnable, Integer>` with a lightweight primitive-int mutable `WorkEntry` class (eliminates per-tick `Integer` boxing).
   - Preserved `RegisterPayloadHandlersEvent` and `ServerTickEvent.Post` handlers.
3. **Structure NBT Legacy ID Migration (20 `.nbt` files)**:
   - Safelength-prefixed NBT `TAG_String` replacements across `data/create_structures_overhaul/structure/*.nbt`:
     - `minecraft:chain` -> `minecraft:iron_chain` (`dark_spooky_house`, `greenhouse`, `miner_hut`)
     - `minecraft:generic.movement_speed` -> `minecraft:movement_speed` (`miner_hut`, `post`, `spooky_house2`, `storage`)
     - `minecraft:generic.knockback_resistance` -> `minecraft:knockback_resistance` (`spooky_house2`, `storage`)
     - `minecraft:generic.follow_range` -> `minecraft:follow_range` (`spooky_house2`, `storage`)
     - `minecraft:zombie.spawn_reinforcements` -> `minecraft:spawn_reinforcements` (`spooky_house2`, `storage`)
     - `forge:entity_gravity` -> `minecraft:gravity` (`miner_hut`, `post`, `spooky_house2`, `storage`)
     - `forge:step_height_addition` -> `minecraft:step_height` (`miner_hut`, `post`, `spooky_house2`, `storage`)
4. **JSON / Data Validation**:
   - All 16 `loot_table/`, 19 `worldgen/structure/`, 1 `worldgen/structure_set/`, and 20 `worldgen/template_pool/` JSONs validated cleanly with zero legacy plural folders, zero `neoforge:item_exists`, and zero recipes/advancements.
