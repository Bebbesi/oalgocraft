# create-aeronautics-x-curios-api-compat (MC 26.4 Port)

- **Mod ID**: `aeronautics_curios_compat`
- **Version**: `2.4`
- **JAR**: `out/jars/aeronautics_curios_compat-2.4.jar` (`61,189` bytes, `24` classes, `max_major=69`)
- **SHA-256**: `ED56273FB5806FBF8DED36D0B083EAE0B572F0B27F3B6B3CB985D52E4E88BB68`
- **Stack**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Curios `26.4` / Aeronautics `1.3.2` / Simulated `1.3.2` / Java `25` (`--release 25`) / Vulkan + SDL3

## Summary of Port Changes
1. **Removed `titamlib` dependency**:
   - Inlined tooltip formatting helpers (`selectTooltip`, `isShiftDown`, `isCtrlDown`, `hints`, `keyHint`, `description`) in `LinkedTypewriterTooltip.java`.
   - Removed unused `datagen/CuriosDataProvider.java` and `datagen/ModDataGenerators.java`.
2. **Curios 26.4 API updates**:
   - `CuriosRendererRegistry.register(...)` -> `ICurioRenderer.register(...)`.
   - `CurioChangeEvent` -> `CurioChangeEvent.Item`.
   - Rewrote `AviatorsGogglesCurioRenderer` to the MC 26.4 `SubmitNodeCollector` + `HumanoidRenderState` + `ModelLayers.PLAYER_ARMOR.head()` API, using Aeronautics' live texture path `aeronautics:textures/entity/equipment/humanoid/aviators_goggles.png` and `ModelPart.loadPose(storePose())`.
3. **MC 26.4 / NeoForge 26.4 API updates**:
   - Replaced all `org.lwjgl.glfw.GLFW` imports and constants with `com.mojang.blaze3d.platform.InputConstants` (`KEY_Y`, `KEY_ESCAPE`, `PRESS`, `Type.KEYBOARD`, `isKeyDown(int)`).
   - `KeyMapping` category migrated to `KeyMapping.Category.register(Identifier)` with lang entry `key.category.aeronautics_curios_compat.main`.
   - `KeyEvent` used for `KeyMapping.matches(KeyEvent)` and `InputConstants.getKey(KeyEvent)`.
   - `DataComponents.BLOCK_ENTITY_DATA` migrated from `CustomData` to `TypedEntityData<BlockEntityType<?>>` (`copyTagWithoutId()`, `TypedEntityData.of(type, tag)`).
   - `CompoundTag` optional getters (`getListOrEmpty`, `getCompound(i)`, `getIntOr`, `getStringOr`, `getIntArray`, `read/store("currentUser", UUIDUtil.CODEC)`).
   - `BlockEntity.loadWithComponents(...)` migrated to `TagValueInput.create(ProblemReporter.DISCARDING, ...)`.
   - `Level.isClientSide` -> `Level.isClientSide()`, `BuiltInRegistries.ITEM.get` -> `getValue` (checking `!= Items.AIR`).
   - `Player.displayClientMessage(..., true)` -> `Player.sendOverlayMessage(...)`.
   - `Player.canInteractWithBlock` -> `Player.isWithinBlockInteractionRange`.
   - `ServerPlayer.getServer()` -> `serverPlayer.level().getServer()`.
   - Client-to-server `PacketDistributor.sendToServer` -> `ClientPacketDistributor.sendToServer`.
   - Removed deprecated `bus = EventBusSubscriber.Bus.*` attributes from `@EventBusSubscriber`.
4. **Mixins (4/4 audited against `simulated-neoforge-26.4-1.3.2.jar`, `JAVA_25`, no refmap)**:
   - `MixinLinkedTypewriterBlockEntity`: `acc$isClientSide` retargeted from `FIELD Level;isClientSide:Z` to `INVOKE Level;isClientSide()Z`.
   - `MixinLinkedTypewriterEntries`: unchanged.
   - `MixinLinkedTypewriterInteractionHandler`: verified `VeilPacketManager$PacketSink;sendPacket([CustomPacketPayload;)V` target in `onKeyPress`.
   - `MixinLinkedTypewriterItemBindHandler`: updated `keyPress` to `InputConstants.PRESS` / `KEY_ESCAPE` / `KeyEvent` / `sendOverlayMessage` / `ClientPacketDistributor.sendToServer`.

## Verification
- `python toolchain\verify_jar.py out\jars\aeronautics_curios_compat-2.4.jar --base-mods C:\oalgo_v3_test\game\mods`:
  - `24 classes, max_major=69, errors=0, warnings=0`
  - Zero GL / GLFW / `GlStateManager` references.
  - All 40 link-check entries are strictly `dev/simulated_team/simulated/*` (not present in `--base-mods`).
- **Caveats**:
  - Not yet live-booted with the Simulated + Aeronautics + Curios bundle.
  - `ClientKeyInputHandler.isAnyOtherKeyDown()` checks an explicit list of standard `InputConstants.KEY_*` constants (covering letters, digits, punctuation, function keys, arrows, navigation, modifiers) instead of iterating GLFW key range.
