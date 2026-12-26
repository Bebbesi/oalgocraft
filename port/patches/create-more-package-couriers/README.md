# create-more-package-couriers — MC 26.4 Port Notes

- **Mod ID**: `cmpackagecouriers`
- **Version**: `2.3.1-mc26.4`
- **Display Name**: Create More: Package Couriers
- **JAR**: `out/jars/cmpackagecouriers-2.3.1-mc26.4.jar` (136,157 B, 52 classes, bytecode major 69 / Java 25)
- **SHA-256**: `E55DAA044BD6E925B5CC2F67089EE31E4073DDA98CF1C60834AFC20650F0AE3F`
- **Mixins**: `cmpackagecouriers.mixins.json` (`JAVA_25`, 6 mixins audited against Create-Suite-26.4 / MC 26.4: `BeltBlockMixin`, `BeltDeployerCallbacksMixin`, `DepotBlockMixin`, `EjectorBlockEntityMixin`, `SawBlockEntityMixin`, `SignBlockEntityMixin`)
- **verify_jar.py**: PASS (`errors=0, warnings=0, 0 new link problems`, 52 changed classes)

## Key Changes
1. Metadata fixed in `gradle.properties` and `META-INF/neoforge.mods.toml` (`modId=cmpackagecouriers`, `version=2.3.1-mc26.4`, license `Lambda License`, author `Krei`, deps `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.10,)`, optional `supplementaries`).
2. Removed stale nested JiJ `META-INF/jarjar/create_factory_abstractions-1.21.1-1.6.0.jar` (and `metadata.json`) plus absent optional compat packages (`compat/cmpackagepipebomb`, `compat/create_factory_logistics`, `compat/factory_abstractions`, `compat/fluidlogistics`).
3. Migrated `stock_ticker/` to **pure Create 6.0.11** (`BigItemStack`, `InventorySummary`, `PackageOrderWithCrafts`, `LogisticsManager`) and standard NeoForge `CustomPacketPayload` (`RegisterPayloadHandlersEvent`, `ClientPacketDistributor`, `PacketDistributor`) replacing Catnip packet registry / `create_factory_abstractions`.
4. Rewrote `PortableStockTickerScreen` for `GuiGraphicsExtractor` (`0xFF` alpha text colors, SDL3 1-based mouse buttons, search/address boxes, scroll grid, order summary, send order).
5. Migrated `BeltBlockMixin` to Transfer API (`Capabilities.Item.BLOCK`, `ResourceHandler<ItemResource>`, `Transaction.openRoot()`).
6. Migrated `PackageCouriersKeys` to SDL3 (`InputConstants.KEY_G`, `KeyMapping.Category.register`, `InputConstants.isKeyDown(key)`, `minecraft.gui.screen()`, `ClientPacketDistributor.sendToServer`), zero GLFW.
7. Migrated `CardboardPlaneSavedData` to `SavedDataType` + `Codec`, clearing `CardboardPlaneManager.INSTANCE` and `CourierTarget.activeTargets` on `ServerStoppedEvent` (zero old-world leaks).
8. Migrated `CardboardPlaneEntityRenderer` to `EntityRenderState` + `SubmitNodeCollector` + `DependentDeferredRegister.createEntityRenderers`; `LocationTransmitterRenderer` to Curios 18 `ICurioRenderer` (`LivingEntityRenderState` + `SubmitNodeCollector`); `CardboardPlaneItemRenderer` removed `CachedBuffers.partial` (missing in 26.4) and `FactoryLogisticsCompat`.
9. Fixed `StockTickerIntegration` (`EntityInteract`), `Utils` (`ChunkPos.pack`, `SignTextSlot`), `CardboardPlaneItem`/`PartsItem`/`LocationTransmitterItem` (`ItemUseAnimation`, `TooltipDisplay`, `ItemContainerContents.copyOne()`, `Prediction.SERVER_ONLY`, `sendOverlayMessage`), `PonderScenes` (Ponder `api.client.*`, `ItemParticleOption`, `ItemStack.OPTIONAL_CODEC`, `Vec3.atCenterOf`, `zombie.Zombie`).
10. Fixed missing comma in `assets/cmpackagecouriers/lang/ru_ru.json:41`.

## Caveats
- `CardboardPlaneItemRenderer.renderPlane`, `CardboardPlaneEntityRenderer.submit`, and `LocationTransmitterRenderer.render` currently omit custom 3D partial-model drawing (Vulkan-safe stub after `CachedBuffers.partial` / `ItemRenderer.renderStatic` removal).
- Absent optional mods (`create_factory_abstractions`, `create_factory_logistics`, `fluidlogistics`, `cmpackagepipebomb`) are dropped.
- `BeltDeployerCallbacksMixin`'s `@Local(name = "collect")` should be checked during Gate 3/4 runtime verification.
