# create-compatible-storage — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `create_compatible_storage`
- **Version**: `2.14.0-mc26.4`
- **Display Name**: `Create: Compatible Storage`
- **Output JAR**: `out/jars/create_compatible_storage-2.14.0-mc26.4.jar`
- **Size**: `105,400` bytes
- **Classes**: `32` (`--release 25`, bytecode major `69`)
- **SHA-256**: `fbd0f5c47236081e32bc22c4dfaac9039fda5227ca9aa982868a1cf06a560fd7`
- **Dependencies**: `neoforge` `[26.4.0-beta,)`, `minecraft` `[26.4,26.5)`, `create` `[6.0.0,)`
- **Verification**: `verify_jar.py`: `[PASS] create_compatible_storage-2.14.0-mc26.4.jar: 32 classes, max_major=69, errors=0, warnings=0` / `check_jar_links.py rc=0: 32 changed classes, 0 new problems`.

## Changes
- Migrated entrypoint `Create_compatible_storage` from legacy Forge `FMLJavaModLoadingContext`/`GatherDataEvent`/`MixinExtrasBootstrap` to NeoForge 26.4 `IEventBus` constructor + `RegisterPayloadHandlersEvent` listener.
- Migrated `CCSNetwork` & `PreciseContraptionInteractionPacket` from `SimpleChannel`/`NetworkEvent` to MC 26.4 `CustomPacketPayload` + `StreamCodec` + `PayloadRegistrar.playToServer`.
- Audited `create_compatible_storage.mixins.json`:
  - Removed `CounterBlockMixin` (targeted uninstalled `earth.terrarium.handcrafted.common.blocks.CounterBlock` and removed `Block.onRemove`).
  - Kept `MountedItemStorageMixin` (`CreateLang`, `getMenuName`, `handleInteraction`, `playOpeningSound`, `playClosingSound` all verified against Create 6.0.11).
  - Updated `ContraptionHandlerClientMixin` injection target to `Lnet/createmod/catnip/api/client/network/ClientNetworkHelper;sendToServer(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V` and switched packet send to `ClientPacketDistributor.sendToServer(...)` with null check on `raycastHit`.
- Migrated all retained `MountedItemStorage` / `SimpleMountedStorageType` / `WrapperMountedItemStorage` / `CrateMenuProvider` classes from legacy `net.minecraftforge.items.*` (`IItemHandler`, `InvWrapper`, `CombinedInvWrapper`, `ItemStackHandler`) to NeoForge 26.4 Transfer API (`ResourceHandler<ItemResource>`, `VanillaContainerWrapper`, `CombinedResourceHandler`, `CreateItemStackHandler`) and `MapCodec`.
- Updated `CCSMountedStorageTypes` to Registrate 1.6.0 2-type-argument `RegistryEntry<MountedItemStorageType<?>, ...>`.
- Updated `CCSContraptionBehaviours` (`net.neoforged.fml.ModList`, `BuiltInRegistries.BLOCK.getValue`), `GingerbreadDoorMovingInteraction` (`getRandom()`), `MountedStorageSoundHandler` (`getRandom()`, `getValue()`, null-safe fallback to `SoundEvents.BARREL_OPEN`), `FurnitureRefurbishedMountedStorage` (`Vec3.atCenterOf`, null check on `clickPoint`).
- Replaced `org.jetbrains.annotations.Nullable` with `org.jspecify.annotations.Nullable`.
- Cleanly dropped obsolete `datagen/` and uninstalled optional compat classes (`ironchest`, `ironshulkerbox`, `stone_zone`, `every_compat`, `handcrafted`), plus `.cache/` build artifacts from resources.
- Kept installed optional compat: `ars_nouveau` (`RepositoryMountedStorage*`), `immersiveengineering` (`CrateMountedStorage*` / `CrateMenuProvider`), `alexscaves` (`GingerbreadDoorMovingInteraction`).
- Fixed `gradle.properties` and `META-INF/neoforge.mods.toml` metadata (`version="2.14.0-mc26.4"`, `displayName="Create: Compatible Storage"`).
