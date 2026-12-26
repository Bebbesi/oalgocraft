# LinearBearing (`linearbearing` 1.3.5)

- Output JAR: `linearbearing-1.3.5-mc26.4.jar` (202511 bytes, 48 classes)
- SHA-256: `21c75e97a85867947f390865c0d19725613e1ce409c364735bf064ce578b828d`

## Changes
- Built in multi-module Gradle project work/aero-cc-linear-pair/ together with linearbearingsfix (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 --release 25)
- Compiled against live aeronautics-neoforge-26.4-1.3.2, offroad-neoforge-26.4-1.3.2, simulated-neoforge-26.4-1.3.2, sable-neoforge-26.4-2.0.7, veil-neoforge-26.4-4.4.1, Create-Suite-26.4, Registrate-MC26.4-1.6.0+nknown, sable-companion-common-1.21.1-1.6.0
- ResourceLocation -> Identifier; DirectionProperty -> EnumProperty<Direction>; level.isClientSide -> level.isClientSide(); player.drop -> Prediction.SERVER_ONLY; Direction.getNormal -> getUnitVec3i; Mth.clamp -> Math.clamp
- ModBlocks: DeferredRegister.createBlocks/createItems, Registries.BLOCK_ENTITY_TYPE, BlockEntityType constructor with Set.of(...), .setId(ResourceKey) on all blocks/items, SoundType.GLASS -> BlockSoundSets.GLASS
- ModComponents: explicit DataComponentType.<List<BlockPos>>builder()
- BubbleGumBlockEntity: implemented sable$hasConstraint() and sable$saveToContraption(Provider) for Sable 2.0.7 StickerBlockEntityExtension
- MagneticPortBlockEntity: updated read() to getFloatOr/getBooleanOr/getIntOr
- LinearBrakePair: fixed raw Enum.valueOf cast
- Blocks: SlipperyCopycatBlock BlockGetter, BubbleGumBlock 6-arg entityInside, AndesiteLampBlock & LinearMovingBlock Orientation neighborChanged, LinearMovingBlock.newBlockEntity via getBlockEntityType().create
- Ponder & Catnip: net.createmod.ponder.api.client.*, META-INF/services/net.createmod.ponder.api.client.registration.PonderPlugin, net.createmod.catnip.api.client.animation.AnimationTickHolder.getRenderTime()
- Renderers (AxisRender, GyroscopicGearboxRenderer, RedstoneConverterRenderer, TorsionalAnchorRenderer): migrated to MC 26.4 BlockEntityRenderer<BE, RenderState> + SubmitNodeCollector.submitBlockModel + PoseStack.rotate
- LinearBearingClient: migrated to DependentDeferredRegister.createBlockEntityRenderers; kept ClientModHandler::onClientSetup, ClientModHandler::onModelBake, LinearBearingClient.registerClient in LinearBearing.<init> for linearbearingsfix bytecode compatibility
- Removed broken CreateBlockEntityTypesMixin (targeted removed Create AllBlockEntityTypes.lambda$static$0); SlipperyCopycatBlock has its own BlockEntityType
- Removed unused ModBlockLootTables; turned ModDataGenerators into GatherDataEvent.Server no-op (8 loot tables already shipped in resources)
- Normalized all recipes (flat string ingredients, preserving neoforge:single fluid ingredients), generated 11 MC 26.4 assets/linearbearing/items/*.json, normalized pack.mcmeta & neoforge.mods.toml & linearbearing.mixins.json (JAVA_25)
