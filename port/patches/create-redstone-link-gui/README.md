# create-redstone-link-gui — MC 26.4 Port Notes

- **Mod ID**: `createredstonelinkgui`
- **Version**: `1.9.3-mc26.4`
- **Display Name**: Create: Redstone Link GUI
- **JAR**: `out/jars/createredstonelinkgui-1.9.3-mc26.4.jar` (225,688 B, 73 classes, bytecode major 69 / Java 25)
- **SHA-256**: `0837030B449215EBBAE7EDF5171BADA4D987E0D104AAF83EB4B6380913929344`
- **Mixins**: none
- **verify_jar.py**: PASS (`errors=0, warnings=0, 0 new link problems`, 73 changed classes)

## Key Changes
1. Metadata fixed in `gradle.properties` and `META-INF/neoforge.mods.toml` (`modId=createredstonelinkgui`, `version=1.9.3-mc26.4`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.0,)`, optional `jei`).
2. Dropped absent optional compat modules: `compat/emi/*` (EMI not installed) and `compat/frequency/{FrequencySymbolsBridge,LinkSymbolSwapMenu}` (`frequency` mod not installed); `FrequencyCompat` replaced with a clean no-op stub.
3. Migrated `RegisterMenuScreensEvent` → `DependentDeferredRegister.createMenuScreens(MODID)` inside client-only nested class `ClientOnlyInit`.
4. Migrated `FrequencyPresetData` from removed `INBTSerializable` / 2-arg `IAttachmentSerializer` to NeoForge 26.4 `IAttachmentSerializer<FrequencyPresetData>` using `ValueInput`/`ValueOutput` + `ItemStack.OPTIONAL_CODEC` (and `NeoForgeRegistries.Keys.ATTACHMENT_TYPES`).
5. Migrated `ClickType` → `ContainerInput`, `Slot` ctors → 5-arg `Slot(..., Slot.Section.*)`.
6. Migrated `ServerPlayer.openMenu(provider, writer)` → `IMenuProviderExtension#writeClientSideData` helper `OpenLinkMenuPayload.createProvider(...)`.
7. Migrated `PacketDistributor.sendToServer(...)` → `ClientPacketDistributor.sendToServer(...)` (keeping `PacketDistributor.sendToPlayer(...)` in `PresetSyncPayload`).
8. Migrated `BlockEvent.BreakEvent` → `net.neoforged.neoforge.event.level.block.BreakBlockEvent`, `GameProfile.getId()/getName()` → `.id()/.name()`, `net.minecraft.Util` → `net.minecraft.util.Util`, `DirectionProperty` → `EnumProperty<Direction>`, `BlockEntity.loadWithComponents(ValueInput)` via `TagValueInput.create(...)`.
9. Migrated all screens/widgets (`AbstractLinkConfigScreen`, `RedstoneLinkToggleWidget`, `FrequencyPresetPanel`, `VoidLinkConfigScreen`, `TinyRedstoneLinkConfigScreen`, `VectorThrusterLinkConfigScreen`, `BlockPreviewRenderer`) to `GuiGraphicsExtractor` (`GuiPipeline.TEXTURED`, `text(...)` with `0xFF` alpha, `item(...)`, `setTooltipForNextFrame`/`setComponentTooltipForNextFrame`, `extractBackground`/`extractRenderState`/`extractContents`/`extractLabels`), `super(..., width, height)`, `minecraft.gui.setScreen(null)` / `minecraft.gui.screen()`, SDL3 1-based mouse buttons (`isLeftMouse()`/`isMiddleMouse()`), `ResolvableProfile.createResolved(...)`, and zero OpenGL/`GlStateManager`/`RenderSystem`.
10. Updated catnip imports (`api.client.outliner.Outliner`, `api.data.Couple`, `api.client.gui.widget.AbstractSimiWidget`), `LocalPlayer.sendOverlayMessage(...)`.

## Caveats
- `BlockPreviewRenderer` renders the block item icon scaled via 2D `Matrix3x2fStack` (no custom 3D partial lever preview without GL/RenderSystem).
- Optional EMI, Frequency Create, and Sable integrations are inactive on MC 26.4 (mods not present).
