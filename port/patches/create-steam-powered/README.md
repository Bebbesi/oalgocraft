# Create: Steam Powered (`steampowered`) — MC 26.4 Port

- **Target stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Temurin JDK 25 (`--release 25`, bytecode major `69`) / Vulkan + SDL3
- **Metadata**:
  - `mod_id`: `steampowered`
  - `mod_name`: `Create: Steam Powered`
  - `mod_version`: `3.2.1-mc26.4`
  - `license`: `GPLv3`
  - `authors`: `[Anvilcraft] tilera, [TeamMoeg] YueSha, khjxiaogu, goumo_g`
  - Dependencies: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.0,)`, `flywheel [1.0.0,)` (optional/client)
- **Output JAR**: `out/jars/steampowered-3.2.1-mc26.4.jar` (283,261 B, 94 classes)
- **SHA-256**: `C998CA71C40D7BDA3233E024DA33E008F53B4231118D267F9B6CFA61677419B1`
- **Verification**: `verify_jar.py` — `[PASS] steampowered-3.2.1-mc26.4.jar: 94 classes, max_major=69, errors=0, warnings=0, 0 new link problems`

## Key Migration Changes
1. Fixed `gradle.properties` and `META-INF/neoforge.mods.toml` real metadata & deps (`steampowered` `3.2.1-mc26.4`, GPLv3, Flywheel optional client dep).
2. Bulk-migrated Catnip (`net.createmod.catnip.api.*`) and Ponder (`net.createmod.ponder.api.client.*`) imports for Create-Suite-26.4.
3. Migrated `SteamPowered.java` config types (`COMMON` -> `LOCAL`, `SERVER` -> `SYNCED`) and capabilities (`Capabilities.Item.BLOCK`, `Capabilities.Fluid.BLOCK`, `Capabilities.Energy.BLOCK`).
4. Migrated energy, fluid, and item storage to NeoForge 26.4 Transfer API (`SimpleEnergyHandler`, `FluidStacksResourceHandler`, `ItemStacksResourceHandler`, `ResourceHandler`, `Transaction`, `FluidUtil.interactWithFluidHandler`).
5. Migrated NBT serialization from `Optional<T>` getters to `getIntOr`/`getFloatOr`/`getBooleanOr` and `FluidStack.OPTIONAL_CODEC` / `ItemStack.OPTIONAL_CODEC`.
6. Migrated `BurnerBlockEntity` fuel lookup to MC 26.4 `DataComponents.COOKING_FUEL` + `ResolvableInt` + `Item.getCraftingRemainder()`.
7. Migrated `ParticleBase` / `SteamParticle` from `TextureSheetParticle` to `SingleQuadParticle` (`getLayer()`, `extract(...)`, `RandomSource` provider) and `SteamPoweredClient` particle registration to `ClientRegistries.PARTICLE_PROVIDER`.
8. Migrated removed `Block.appendHoverText` overrides from `DynamoBlock`, `BoilerBlock`, `BurnerBlock`, and steam engine blocks into an `ItemTooltipEvent` listener in `SteamPoweredClient` (using `Minecraft.getInstance().hasShiftDown()` / `.hasControlDown()`).
9. Migrated `SPFluids` to `CreateRegistrate.standardFluid("steam")` with `ExtendedFluidProperties.Builder` void setters.
10. Migrated `SPBlocks` (`BlockSoundSets.METAL`, `BlockStateGen` supplier lambdas, dropped obsolete `OldFlywheelGenerator`), `SPTabs` (`setCreativeTab`), `SPBlockEntities` (explicit `NonNullFunction` casts for `renderer(...)`).
11. Migrated `OldEngineRenderer` and `AbstractSPFlywheelRenderer` to `com.simibubi.create.foundation.render.{CachedBuffers,CreateSuperByteBuffer,RenderTypes}` and `LightCoordsUtil.getLightCoords`.
12. Replaced `level.random` with `level.getRandom()`, `RedStoneWireBlock` with `RedstoneWireBlock`, `DirectionProperty` with `EnumProperty<Direction>`, `InteractionResult.PASS_TO_DEFAULT_BLOCK_INTERACTION` with `TRY_WITH_EMPTY_HAND`, and `Block.simpleCodec` with `MapCodec.unit`.
13. Zero `org.lwjgl.glfw`, `org.lwjgl.opengl`, `GlStateManager`, or `dev.oalgocraft.port` references. All blocks/items registered via Registrate 26.4 (`BlockBuilder`/`ItemBuilder` call `.setId(ResourceKey)`).
