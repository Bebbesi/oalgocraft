# createmechanicalcompanion — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `createmechanicalcompanion`
- **Version**: `1.9-mc26.4`
- **Display Name**: `Create Mechanical Companion`
- **Output JAR**: `out/jars/createmechanicalcompanion-1.9-mc26.4.jar`
- **Size**: `348,412` bytes
- **Classes**: `52` (`--release 25`, bytecode major `69`)
- **SHA-256**: `e5285090fb52902d36bfa4b22872d46b12c643d0d3c116934ef5322251451f59`
- **Dependencies**: `neoforge` `[26.4.0-beta,)`, `minecraft` `[26.4,26.5)`, `create` `[6.0.0,)`, optional `curios` `[0,)`
- **Verification**: `verify_jar.py`: `[PASS] createmechanicalcompanion-1.9-mc26.4.jar: 52 classes, max_major=69, errors=0, warnings=0` / `check_jar_links.py rc=0: 52 changed classes, 0 new problems`.

## Changes
- Migrated all item registrations in `ModItems` to `ITEMS.registerItem(...)` (auto-populates MC 26.4 item IDs), `SpawnEggItem(props.spawns(...))`, and new `TooltipDisplay` `appendHoverText` signature.
- Migrated entity registrations in `ModEntities` to `Registries.ENTITY_TYPE` and `EntityType.Builder.build(ResourceKey)`.
- Migrated client registrations in `CreateMechanicalCompanion` to NeoForge 26.4 `DependentDeferredRegister` (`EntityRenderers`, `MenuScreen`, `ParticleProviders`), guarded by `FMLEnvironment.getDist().isClient()`.
- Migrated `CustomWolfModel`/`WolfRenderer`/`IllagerEngineerRenderer`/`PotatoCannonIllagerRenderer` to MC 26.4 extract → submit rendering (`CustomWolfRenderState`, `IllagerRenderState`, `EntityModel`, `MobRenderer`, `ItemInHandLayer`).
- Migrated `CogParticle` to `SingleQuadParticle` (`Layer.TRANSLUCENT`, `RandomSource` provider).
- Migrated `CompanionFoundryEntity` and `CustomWolf` inventories/tanks to Create 6.0.11 `CreateItemStackHandler` / `CreateFluidTank`, `IMenuProviderExtension#writeClientSideData`, `ValueInput`/`ValueOutput` (and `getIntOr`/`getStringOr`/`getCompoundOrEmpty`), `EntityDataSerializers.STRING` sync, `setOwner`, `canTeleport`, `doHurtTarget`/`hurtServer`, and `setInvulnerableTime(0)`.
- Migrated `CompanionFoundryBlock` `onRemove` → `affectNeighborsAfterRemoval` and `serverPlayer.openMenu(foundry)`.
- Migrated `CompanionFoundryRenderer` to `net.createmod.catnip.api.client.render.{CachedBuffers,SuperByteBuffer}` and `RenderTypes.solidMovingBlock()`.
- Migrated `ModPonderScenes` to `net.createmod.catnip.api.math.Pointing` and `Vec3.atCenterOf`.
- Migrated `CompanionFoundryMenu`/`WolfMenu` to `ResourceHandlerSlot` + `Slot.Section.{CONTAINER,INVENTORY,HOTBAR}` and `ModMenuTypes` to `net.neoforged.neoforge.network.ExtendedMenuSupplier`.
- Migrated `CompanionFoundryScreen`/`WolfScreen` to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `0xFF404040` explicit text alpha, `extractLabels`/`extractBackground`/`extractRenderState`, and `getRawHoveredSlot()`.
- Migrated Curios compat (`MechanicalWolfLink`, `MechanicalWolfLinkRenderer`, `ICurioRenderer.register` guarded by `ModList.get().isLoaded("curios")`).
- Removed deleted NeoForge `VillagerTradesEvent`/`WandererTradesEvent` hooks in `ForgeEventHandler`.
- Removed duplicate plural `data/createmechanicalcompanion/structures/` directory and patched **50** legacy `minecraft:generic.*` attribute strings in `data/createmechanicalcompanion/structure/illager_workshop.nbt` (0 remaining).
- Fixed `gradle.properties` and `META-INF/neoforge.mods.toml` metadata (`version="1.9-mc26.4"`, `displayName="Create Mechanical Companion"`).
- Note: `IllagerEngineer`/`PotatoCannonIllager` spawn eggs, `CompanionFoundry`, `MechanicalWolfLink`, `BlueprintPaintingItem` (`reflection` helper for private `Painting.setVariant`), and `ModPonderPlugin` all preserved.
