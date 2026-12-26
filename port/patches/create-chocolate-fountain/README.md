# create-chocolate-fountain (1.21.1 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `create_chocolate_fountain`
- **Version**: `1.1.0`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/create-chocolate-fountain/repo` (`flaulox`, `1.1.0`)
- **Output JAR**: `out/jars/create_chocolate_fountain-26.4-1.1.0.jar`
- **Dependencies**: `create >= 6.0.11` (`Create-Suite-26.4.jar`)
- **Self-check**: `PASS` — 18 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- Removed optional `ConfectioneryCompat` and `ThirstCompat` (neither mod is in live pack).
- `Create_chocolate_fountain`: `net.createmod.catnip.api.client.lang.FontHelper`, `net.createmod.ponder.api.client.PonderIndex`, registered `ChocolateFountainRenderer` via `DependentDeferredRegister.createBlockEntityRenderers`.
- `ChocolateFountainBlock`: `getMaxY()`, 8-arg `updateShape`, `affectNeighborsAfterRemoval`, 6-arg `neighborChanged`, `isClientSide()`.
- `ChocolateFountainBlockEntity`: `Capabilities.Fluid.BLOCK`, `CreateFluidTank` + `FluidHelper.isSame(...)`, `SoundEvents.{HONEY_DRINK,GENERIC_EAT}.value()`.
- `ChocolateFountainRenderer`: `net.createmod.catnip.api.client.render.FluidRenderHelper`, `RenderTypes.translucentMovingBlock()`, `PoseStack.rotateDegrees(Axis.YP, ...)`.
- `BeeCalmingMixin`: migrated to `net.minecraft.world.entity.animal.bee.Bee`, `setPersistentAngerEndTime(long)`, and `customServerAiStep(ServerLevel)` (throttled scan every 16 ticks via `(bee.tickCount & 15) == 0` + `level.isLoaded(pos)` guard).
- `ponder/*`: migrated to `net.createmod.ponder.api.client.*`, `CreateFluidTank.fill(content, false)`.
- `create_chocolate_fountain.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed stale refmap.
- Normalized recipe/item definition JSONs, updated `neoforge.mods.toml` and `pack.mcmeta` (`[104,0]..[129,0]`).
