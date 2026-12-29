# Dyson Cube Project (`dysoncubeproject`) — MC 26.4 Port Notes

- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Temurin JDK 25 (`major=69`) / native Vulkan (RenderPearl + OIT)
- **Parent Suite:** `CC-Suite-26.4.jar` (`computercraft` `1.122.0`, `advancedperipherals` `0.7.62b+26.4`) + `ccdysoncube` addon
- **Required Runtime Dependency:** `titanium` `>= 4.0.19` (provided by `Titanium-Suite-26.4.jar`)
- **Upstream Base:** Official MIT source `InnovativeOnlineIndustries/Dyson-Cube-Project` branch `26.1` (tag `26.1-1.0.5a`, commit `ce30b76`), cleanly ported and compiled from source against MC `26.4`, NeoForge `26.4.0.32-beta`, and `Titanium-Suite-26.4.jar`. Replaces KTA `1.21.1` `dysoncubeproject-1.0.5.jar` while preserving 100% of registry IDs (`em_railejector_controller`, `ray_receiver_controller`, `multiblock_structure`, `solar_sail`, `solar_sail_package`, `beam`, `beam_package`, `railgun`, `ray`, `sphere_component_solar_sail`, `sphere_component_beam`), advancements, recipes, loot tables, and all public APIs required by `ccdysoncube`.

## Key MC 26.4 / Vulkan Port Changes

1. **Native Vulkan + Full OIT RenderPipelines (`DCPRenderTypes.java` & all 10 GLSL shaders):**
   - Ported all 5 custom pipelines (`dyson_sun`, `hologram`, `holo_hex`, `rail_electric`, `rail_beam`) to MC 26.4 RenderPearl (`com.mojang.renderpearl.api.pipeline.*`, `net.minecraft.client.renderer.pipeline.RenderPipelines`, `BindGroupLayouts`, `RenderSetup.builder`).
   - Updated depth test to Reverse-Z (`CompareOp.GREATER_THAN_OR_EQUAL`, `depthWrite=false`).
   - Registered dynamic OIT-aware pipelines via `RegisterRenderPipelinesEvent.registerDynamicPipelines` + `registrar.registerOit(...)` (`OIT_ADDITIVE` on `rail_electric`) so all translucent beams, arcs, holograms, and Dyson Sun work in Classic Transparency, Improved Transparency (OIT), and Iris Bliss-Vulkan without `IllegalStateException`.
   - Upgraded all 10 core shaders (`holo_hex`, `hologram`, `rail_beam`, `rail_electric`, `dyson_sun` `.vsh`/`.fsh`) to `#version 330` + `#extension GL_ARB_separate_shader_objects : require`, `#include <minecraft:...>`, explicit `layout(location = N)` matching `DefaultVertexFormat.POSITION_COLOR` / `POSITION_TEX_COLOR`, `oit.glsl` output stages, and zero-cross normal guard in `holo_hex.fsh`.
2. **Sky & BlockEntity Renderers (`SkyRender.java`, `EMRailEjectorRender.java`, `RayReceiverRender.java`, `ClientSetup.java`):**
   - Migrated `SkyRender` from removed `MultiBufferSource`/`AfterSky` buffer flushing to `SubmitCustomGeometryEvent` using `DCPRenderTypes.dysonSun()` with camera `depthFar` clamping so the Dyson Sun never clips at low render distances.
   - Migrated `PoseStack.mulPose(Axis.*.rotationDegrees(...))` -> `PoseStack.rotateDegrees(...)`, `Mth.clamp` -> `Math.clamp`, added null guard on `getStandaloneModel`, and migrated BER registration to `RegisterEvent` (`ClientRegistries.BLOCK_ENTITY_RENDERER`).
   - Eliminated `META-INF/accesstransformer.cfg` completely by using public `ClientLevel.destructionProgress()` + `ClientLevel.destroyBlockProgress(...)` in `ClientSetup.forwardDestroyProgress(...)` (0 ATs, 0 Mixins).
   - Removed `org.lwjgl.glfw.GLFW` imports from `SubscribeDysonGuiAddon` / `UnsubscribeDysonGuiAddon` (`0` LWJGL/GL bytecode refs).
3. **Gameplay, SavedData, Menus, Commands & Data Schemas:**
   - Updated `DysonSphereProgressSavedData` to MC 26.4 `SavedDataType(id, constructor, codec)` and `HolderGetter.Provider` (matching Titanium 26.4 `INBTSerializable` on `DysonSphereStructure`).
   - Updated `EMRailEjectorBlockEntity` / `RayReceiverBlockEntity` to `sp.openMenu(this)` + `IMenuProviderExtension.writeClientSideData(...)` writing `TileEntityLocatorInstance` so Titanium's `BasicAddonContainer` opens cleanly over the network.
   - Updated `DysonCubeProject` commands to `CommandPermissionLevels.LEVEL_OWNERS` and `SuggestionContext.suggest`, and controller `playerDestroy` overrides to `(ServerLevel, ServerPlayer, ...)`.
   - Updated both block loot tables to MC 26.4 `LootPool.CODEC` (`"condition": {"type": "minecraft:survives_explosion"}` + integer `"rolls": 1`) and fixed `advancement/main/root.json` background to `"minecraft:block/iron_block"`.
   - Updated `META-INF/neoforge.mods.toml`: `loaderVersion="[4,)"`, `neoforge="[26.4.0.32-beta,26.5)"`, `minecraft="[26.4,26.5)"`, `titanium="[4.0.19,)"` (`AFTER`), `version="1.0.5"`.

## Verification Summary

- **`verify_patched_jar.py`:** PASS (`528,023` B, `37` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- **`javap -v -p`:** `37/37` classes PASS (`rc=0`); `24/24` non-client classes have `0` direct client references; `100%` `ccdysoncube` API parity (`Config.POWER_PER_SAIL`, `RayReceiverBlockEntity.getDysonSphereId`, `EMRailEjectorBlockEntity.getDysonSphereId`, `DysonSphereProgressSavedData.{get,getSpheres}`, `DysonSphereStructure.{getSolarPanels,getBeams,getMaxSolarPanels,getMaxBeams,getProgress,getStoredPower}`).
- **Temurin 25 `java -Xverify:all`:** `37/37` classes verified (`323` methods/ctors, `102` fields, `0` errors) against MC `26.4`, NeoForge `26.4.0.32-beta`, `Titanium-Suite-26.4.jar`, and `CC-Suite-26.4.jar`.
- **Vulkan SPIR-V Shader Verification (`lwjgl-shaderc-3.4.3-mojang`, `auto_map_locations=false`):** `48/48` shader compilations PASS across all 6 shader variants x Non-OIT + all 3 OIT stages (`DEPTH_BOUNDS`, `TRANSMITTANCE`, `ACCUMULATE`) x `.vsh`/`.fsh`.
- **Data/Asset Audit:** `54/54` JSONs valid, `0` UTF-8 BOMs, `0` ATs, `0` Mixins, `0` `.cache` files.
- **Dry-Run `merge_mod_jars.py --strict-collisions` atop `CC-Suite-26.4.jar`:** PASS (`3` mods, `1,196` classes, `0` split packages, `0` resource collisions, `0` warnings, `1` merged JSON, fused JAR PASS on `verify_patched_jar.py`).
