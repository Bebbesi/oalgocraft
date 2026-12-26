# create-ender-gateway — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `createendergateway-1.2.0.jar`
- **Output JAR**: `createendergateway-1.2.0-mc26.4.jar`
- **SHA-256**: `8f3a447c7c81774e2881d06d40da9fab664cfb796de94cf07f15e028376c3f05`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Removed obsolete `datagen/` providers and `EGDatagen.java` (generated resources already bundled).
- Migrated `catnip` -> `catnip.api.*`, `ponder.api.*` -> `ponder.api.client.*`, `BlockUtil` -> `net.minecraft.util.BlockUtil`, `DimensionTransition` -> `TeleportTransition`, `SimpleCriterionTrigger` -> `advancements.triggers.*` (`Optional<Holder<LootItemCondition>>`).
- Migrated `GatewayBlockEntity` (`ValueInput`/`ValueOutput`, `HolderGetter.Provider`), `SyntheticEyeEntity` (`ValueInput`), `SyntheticEyeItem` (`InteractionResult`, `Vec3.atCenterOf`, `SwingAnimation.DEFAULT`), `DimensionalTunerItem` (1-arg `sendOverlayMessage`).
- Migrated `GatewayPortalBlock` & `VerticalGatewayBlock` (`EnumProperty<Direction>`, `affectNeighborsAfterRemoval`, 4-arg `getCloneItemStack`, 6-arg `entityInside`, `PlacementHelpers.register(helper)`, `Math.clamp`, `Vec3.atCenterOf`).
- Migrated `FixedOrientationJigsawStructure` (`VerticalAnchor.Context.from`) & `FixedOrientationJigsawPlacement` (`HolderGetter.Provider`, reflection on private `JigsawPlacement.{getRandomNamedJigsaw,addPieces}`, `getMinY()`/`getMaxY()`).
- Migrated `EGFluids` to `BaseFlowingFluid`, `EGBlocks` to `BlockSoundSets.COPPER_GRATE`, `EGCreativeTabs` via `BuiltInRegistries.CREATIVE_MODE_TAB.getResourceKey`.
- Removed legacy `BlockEntityWithoutLevelRenderer` item renderers (`CustomRendererItemExtension`, `GatewayPortalRenderer`); migrated `GatewayBlockEntityRenderer` to `SubmitNodeCollector`/`BlockEntityRenderState` and `CreateEnderGatewayClient` to `DependentDeferredRegister`.
- Set real `modId=createendergateway`, `version=1.2.0-mc26.4`, `displayName="Create: Ender Gateway"`, `JAVA_25` `createendergateway.mixins.json` (client `IrisIdMapMixin`, optional `iris`).
