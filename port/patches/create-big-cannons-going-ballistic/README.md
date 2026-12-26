# create-big-cannons-going-ballistic (`cbc_going_ballistic`) — MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 Port

- **Mod ID**: `cbc_going_ballistic`
- **Version**: `0.3.4-mc26.4`
- **Output JAR**: `out/jars/cbc_going_ballistic-0.3.4-mc26.4.jar` (215,276 B, 65 classes, max bytecode major `69`)
- **SHA-256**: `053A26CDE309118C2A81C22925890C7836F54BB95081404B95E478ACDB9DE543`
- **Dependencies**: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.11,)`, `createbigcannons [5.11.7,)`.
- **Optional guarded mixins** (`GoingBallisticMixinPlugin`): `create_radar`, `sable`, `cbc_terminal_ballistics`.

## Summary of Changes
1. **Reload Listeners (5 classes)**: Migrated `BallisticsParameterReloadListener`, `CannonComponentReloadListener`, `ItemProjectileReloadListener`, `ProjectileMassReloadListener`, and `PropellantReloadListener` from `SimpleJsonResourceReloadListener(Gson, String)` + `AddReloadListenerEvent` to `SimplePreparableReloadListener<Map<Identifier, JsonElement>>` + `FileToIdConverter` + `AddServerReloadListenersEvent`.
2. **NBT / Data Serialization**:
   - `BallisticProjectileHelper`: removed `FluidTank`/`getFluidType()`, used `TagValueOutput`, `ListTag.getCompoundOrEmpty`, `Optional` `getList`/`getCompound`, `ItemStack.CODEC`, `FluidStack.OPTIONAL_CODEC`, and `FluidTags.LAVA` density fallback.
   - `ItemStackSelector`: `TagParser.parseCompoundFully`, `ItemStack.CODEC`, `CompoundTag.keySet()`, `NumericTag.doubleValue()`.
3. **Events / Client / Sounds**:
   - Removed deprecated `bus = EventBusSubscriber.Bus.*` from `GoingBallisticClientTooltipEvents` and `GoingBallisticPonderClient`.
   - `GoingBallisticClientTooltipEvents`: replaced `Screen.hasShiftDown()` with `InputConstants.isKeyDown(InputConstants.KEY_LSHIFT / KEY_RSHIFT)`.
   - `AbstractCannonProjectileBlockDamageMixin`: `state.getSounds(level)` + `sound.breakSound().ifPresent(...)`.
4. **Verification**: Static `verify_jar.py` PASS (`65 classes, max_major=69, errors=0, warnings=0`, zero GL/GLFW/GlStateManager). Note: `check_jar_links.py` lists `rbasamoyai/createbigcannons/*` classes because `createbigcannons-5.11.7-mc26.4.jar` is staged in `out/jars/` (not yet in `C:\oalgo_v3_test\game\mods\`).
