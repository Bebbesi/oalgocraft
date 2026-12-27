# Create: Ballast (`ballastmod` `0.1.1`) — MC 26.4 Port

- **JAR**: `out\jars\ballastmod-26.4-0.1.1.jar`
- **Size**: `27,762` bytes
- **Classes**: `8` (`max_major=69`, Java 25 `--release 25`)
- **SHA-256**: `25B18437C61352E63ADE417D6DB80514718B3D43AF03B2A72B8D4004E5C375D0`
- **Verification**: `verify_jar.py`: `PASS`, `errors=0, warnings=0`, `check_jar_links.py rc=0: 8 changed classes, 0 new problems`.

## Changes
1. **Metadata & Resources**:
   - Normalized `META-INF/neoforge.mods.toml` (`modLoader="javafml"`, `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `modId="ballastmod"`, `version="0.1.1"`).
   - Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
   - Generated `assets/ballastmod/items/ballast_stones.json`.
   - Flattened 7 recipe ingredients in `data/ballastmod/recipe/ballast_stones.json` to MC 26.4 string format.
2. **MC 26.4 / NeoForge 26.4 API Migration**:
   - `BallastBlocks`: `SoundType.GRAVEL` -> `BlockSoundSets.GRAVEL`, `PushReaction.DESTROY` -> `PushReaction.POPPED`, 4-arg `isViewBlocking`, `DeferredRegister.Blocks.registerBlock` with `Supplier<Properties>`.
   - `BallastItems`: explicit `.setId(ResourceKey<Item>)` on `Item.Properties`.
   - `BallastLayerBlock`: removed `CODEC`, updated 8-arg `updateShape`, `ItemInteractionResult` -> `InteractionResult`, `level.isClientSide()` / `level.getRandom()`, `SoundEvents.GRAVEL.{break,place}Sound().ifPresent(...)`, moved hover text to `BallastBlockItem`.
   - `BallastBlockItem`: migrated `appendHoverText` to `(ItemStack, TooltipContext, TooltipDisplay, Consumer<Component>, TooltipFlag)` using `Minecraft.getInstance().hasShiftDown()` safely.
   - `BallastMod`: removed `EventBusSubscriber.Bus` parameter.
   - `BallastDispenseBehavior`: retained as helper method (MC 26.4 replaced `DispenserBlock.DISPENSER_REGISTRY` with data-driven `DispenseBehavior` codecs).

## Caveats
- Automatic dispenser shovel/ballast placement registration via `DispenserBlock.DISPENSER_REGISTRY` was removed because MC 26.4 uses data-driven `DispenseBehavior` codecs (`BallastDispenseBehavior.tryDispense` helper retained).
- `BallastBlockItem.isShiftDownSafe` checks `Minecraft.getInstance().hasShiftDown()` inside a `try/catch (Throwable)` guard (only invoked client-side by tooltip rendering).
