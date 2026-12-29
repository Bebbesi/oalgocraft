# Redstone Remote Desk - MC 26.4 / NeoForge 26.4.0.32-beta Port Notes

- **Mod ID:** `remotedesk` (`Redstone Remote Desk`)
- **Version:** `1.0.2-mc26.4` (MIT License, upstream author `MamaeMDL`)
- **Upstream Check:** CurseForge latest release targets MC `1.21.1` (`remotedesk-1.0.2-neoforge-1.21.1.jar`); no upstream `26.1`-`26.4` release exists. Ported cleanly from the MIT `1.21.1` artifact for MC `26.4` / NeoForge `26.4.0.32-beta` / native Vulkan.
- **Target Runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` (`FML 13`) / Temurin JDK `25` (`major=69`, `JAVA_25`) / Native Vulkan (`0` OpenGL refs)
- **Target Parent Suite:** `Mekanism-Suite-26.4.jar` (recipes reference Mekanism components; `javafml`, shared client+server)
- **Artifact:** `remotedesk-26.4.jar` (`2,275,449` B | `301` classes | `SHA-256: 8d697f4fdada3b32689bebe9483e49cd5bcb9f5632eeee6e456f5ab6d0acc435` | `MD5: d07217fee6ec19eb51a19b739b852d51`)

## MC 1.21.1 -> MC 26.4 / Native Vulkan Changes

1. **Mod Lifecycle, Registration & Transfer API:**
   - Replaced removed `net.minecraft.util.Tuple` workQueue in `RemotedeskMod` with a clean internal `WorkItem` class; switched networking registration to `PayloadRegistrar.playToServer` inside `RegisterPayloadHandlersEvent`; guarded client registration via `FMLEnvironment.getDist() == Dist.CLIENT`.
   - Migrated all 70 blocks in `RemotedeskModBlocks` to `DeferredRegister.Blocks.registerBlock(...)` accepting injected `BlockBehaviour.Properties` (`setId` safe), `BlockSoundSets.STONE`/`GLASS`, `EnumProperty<Direction>`, `propagatesSkylightDown(BlockState)`, `getLightDampening(BlockState)`, `getCloneItemStack(..., boolean)`, `onDestroyedByPlayer(..., ItemStack, boolean, FluidState)`, `updateShape(..., LevelReader, ScheduledTickAccess, ...)`, `neighborChanged(..., Orientation, boolean)`, `affectNeighborsAfterRemoval(...)`, `shouldRedstoneWireConnectTo(...)`, `getAnalogOutputSignal(..., Direction)`, and `Fluids.WATER.getSource()`.
   - Migrated `RemotedeskModItems`, `KeyboardItem`, and `USBConfiguratorItem` to `DeferredRegister.Items.registerItem(...)` with injected `Item.Properties`.
   - Migrated all 40 BlockEntities in `RemotedeskModBlockEntities` to typed `BlockEntityType` constructors (`new BlockEntityType<>(factory, block.get())`), `@EventBusSubscriber(modid = "remotedesk")` (no removed `Bus.MOD`), MC 26.4 `ValueInput`/`ValueOutput` (`loadAdditional`, `saveAdditional`, `ContainerHelper`), `getUpdateTag(HolderGetter.Provider)`, and NeoForge 26.4 Transfer API (`Capabilities.Item.BLOCK` + `VanillaContainerWrapper.of(be)` replacing removed `SidedInvWrapper`).
2. **Procedures, Dedicated Server Safety & Multiplayer Desk Labels:**
   - Replaced `ResourceLocation` -> `Identifier`, `BuiltInRegistries.SOUND_EVENT.get(...)` -> `.getValue(...)`, `CompoundTag.get*` -> `.get*Or(...)`, `Player.displayClientMessage` -> `sendSystemMessage`/`sendOverlayMessage`, and `BlockEntity.loadWithComponents(CompoundTag, Provider)` -> `RemotedeskNbtHelper.loadBlockEntity(...)` via `TagValueInput.create(ProblemReporter.DISCARDING, lookup, tag)`.
   - Replaced removed `ServerPlayer.openMenu(MenuProvider, BlockPos)` across all 32 desk/tablet GUI procedures with `RemotedeskNbtHelper.openDeskMenu(...)` implementing `IMenuProviderExtension.writeClientSideData(...)`.
   - Fixed dedicated-server crash & multiplayer label bug: removed client-only `EditBox` references from server-side `DeskGUIButtonProcedure` / `DeskGUIOpenedProcedure`, stripped unused `ItemStackHandler`/`guistate` from `DeskGUIMenu`, and serialized the typed `String label` inside `DeskGUIButtonMessage` (`ClientPacketDistributor.sendToServer`), persisting via `setChanged()` + `sendBlockUpdated(...)`.
3. **Pure Native Vulkan Rendering (`0` OpenGL / `0` `RenderSystem`):**
   - Ported `DeskGUIScreen` to MC 26.4 `AbstractContainerScreen` (`GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `extractBackground`, `extractLabels`, `extractRenderState`, `setTooltipForNextFrame`, `KeyEvent`, `resize(int, int)`).
   - Replaced legacy OpenGL `RenderItemProcedure` (`RenderLevelStageEvent` + `RenderSystem` + full-render-distance chunk scan) with `DeskLabelRenderer` implementing MC 26.4 `BlockEntityRenderer` + `BlockEntityRenderState` + `SubmitNodeCollector.submitText(...)` (`poseStack.rotateDegrees`), registered via NeoForge 26.4 `DependentDeferredRegister.BlockEntityRenderers` (`RemotedeskClient`) for all 8 `minecraft:desk` BlockEntities alongside `DependentDeferredRegister.MenuScreen` for `DESK_GUI`.
4. **Resources, Recipes & Fusion Hygiene:**
   - Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`), `pack.mcmeta` (`min_format: 104`, `max_format: 129`), and relocated logo to `assets/remotedesk/logo.png` (zero collision during suite fusion).
   - Generated MC 26.4 `assets/remotedesk/items/<id>.json` item model definitions for all 72 registered items.
   - Rescued and migrated all 7 crafting recipes (including 6 previously stranded in legacy `data/remotedesk/recipes/` and `dimmer_redstone_lamp_recipe.json`) into `data/remotedesk/recipe/` using MC 26.4 string ingredient format (`#c:glass_panes` replacing `forge:stained_glass_panes`) and `"result": {"id": ...}`; removed empty NUL-filled `analog_lever_recipe.json` and legacy plural `data/minecraft/tags/blocks/`.
   - Migrated all 70 block loot tables under `data/remotedesk/loot_table/blocks/*.json` to MC 26.4 `LootPool.CODEC` (integer `"rolls": 1`, singular `"condition": {"type": "minecraft:survives_explosion"}`).

## Verification

- `verify_patched_jar.py`: **PASS** (`2,275,449` B, `301` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- `javap -v -p`: **301/301 PASS** (`0` errors; `0` client-only class references in non-`client/` classes).
- Temurin 25 `-Xverify:all -XX:AOTMode=off` classlink against live `Mekanism-Suite-26.4.jar` + MC `26.4` + NeoForge `26.4.0.32-beta`: **301/301 OK (`fail=0`)**.
- Dry-run `merge_mod_jars.py --strict-collisions` atop `Mekanism-Suite-26.4.jar`: **PASS** (`0` split packages, `0` resource collisions, `0` warnings; fused test JAR passed `verify_patched_jar.py`).
