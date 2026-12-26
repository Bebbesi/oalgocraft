# BBL Core: MC 26.4 port

- **Slug:** `bblcore`
- **Upstream repository:** `https://github.com/benbenlaw/BBL-Core`
- **Branch / commit:** `26.3` @ `b74a3f7ad6372a6ac5c08cdad2d74a7efd9d19fc`
- **Licence (LICENSE file at that commit):** MIT (Copyright (c) 2025 benbenlaw)
- **Mod id / version:** `bblcore` / `12.6.12`
- **Dependencies:** none; the JEI integration is optional
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `bblcore-26.4-12.6.12.jar`

## Changes

- Minecraft 26.4, NeoForge `26.4.0.32-beta`, JEI `32.5.0.16`; dependency ranges `[26.4,26.5)` and `[26.4,)`.
- **API change:** `FluidType` is merged into `Fluid` in 26.4. `FluidDeferredRegister` creates `CoreFluid extends BaseFlowingFluid`; `FluidRegistryObject` has the type parameters `<FLUID, BLOCK, BUCKET>`.
- **API change:** `SyncableBlock` no longer declares `codec()`, because blocks have no codec any more.
- Bucket dispenser behaviour is set on the bucket item. `registerBucketDispenserBehavior()` stays as a deprecated method that does nothing.
- All slots pass a `Slot.Section`. Text colours in `ColorUtils` are a table equal to the vanilla sign text colours.
- `IntegratedServerMixin` follows the new `MinecraftServer` constructor; loot conditions, recipe unlock triggers, tooltips and the whitelist button use the 26.4 API.

## Removed or degraded

- `FluidRegistryObject.getFluidType()` and `FluidDeferredRegister.getFluidTypeEntries()` are gone, because 26.4 has no separate fluid type. Use the fluid itself.

## Build and checks

- `build`: successful (the project has no tests).
- `check_jar.py`: OK. The targets, handler arguments and shadows of all mixins were compared statically with the 26.4 classes: no mismatch.
- Not tested in game.
