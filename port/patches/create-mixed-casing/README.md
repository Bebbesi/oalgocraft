# create-mixed-casing — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_mixed_casing-1.21.1-1.1.1.jar`
- **Output JAR**: `create_mixed_casing-1.1.1-mc26.4.jar`
- **SHA-256**: `43a070aa8fd7efe89af772857b25d6aa6ddf1ebac6525b73e4f350ba43038d02`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Fixed 3 Vineflower `instanceof var encased` patterns -> `instanceof EncasedBlock encased`.
- Migrated `catnip` -> `catnip.api.*`, `ponder.api.*` -> `ponder.api.client.*`, `Configs` `Type.SYNCED`, `MixedCreativeTab` `getResourceKey`, `MixedGearboxBlock` 4-arg `getCloneItemStack`, `MixedVerticalGearboxItem`, `MixedWrenchItemDecorator` (`void` `extractMainDecorations` + `Matrix3x2fStack`).
- Removed obsolete OpenGL/RenderSystem render classes (`MixedRenderStateShard`, `MixedRenderType`); made `MixedWrenchItemOverlay` a Vulkan-safe no-op; removed `ModelEvent.RegisterAdditional` in `Client.java`.
- Removed obsolete datagen `.blockstate(...)`/`.model(...)`/`.addLayer(...)` lambdas in `MixedBuilderTransformers` & `MixedBlocks` (`BlockSoundSets.NETHERITE_BLOCK`); fixed erased Registrate generics in `MixedBlocks` & `MixedBlockEntityTypes`.
- Updated `KineticsScenes` (`Holder.direct(SoundEvents.ANVIL_LAND/ANVIL_USE)`).
- Audited all mixins against live `Create-Suite-26.4.jar`: moved `BeltModelMixin`, `EncasedCogCTBehaviourMixin`, and `jei.ItemApplicationCategoryMixin` to `"client"`; removed empty `PlacementCreateMixin` and obsolete `BuilderTransformersMixin`; fixed `MixinConfigPlugin` typo (`ItemApplicationCategoryMixin`, `getRefMapperConfig() -> null`); fixed `WrenchItemRendererMixin` descriptor to `com.simibubi.create.foundation.render.MultiBufferSource`; updated `BeltBlockMixin` (`BlockSoundSet` record), `ManualAppRecipeMixin` (`(ProcessingRecipe<?,?>)(Object)this`, `getValue`, `asEquipmentSlot`), `jei.ItemApplicationCategoryMixin` (`0xFFFFFFFF`, `graphics.text`, `Matrix3x2fStack`).
- Updated `BeltModelMixin` & `WrenchItemRendererMixin` legacy 1.21.1 model/skin NBT hooks to clean MC 26.4 Vulkan-safe mixins.
- Set real `modId=create_mixed_casing`, `version=1.1.1-mc26.4`, `displayName="Create: Mixed Casing"`, `JAVA_25` mixins, `pack.mcmeta` (`min_format`/`max_format`).
