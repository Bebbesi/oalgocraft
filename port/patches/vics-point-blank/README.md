# Vic's Point Blank (MC 26.4 Port Notes)

- **Origin:** `pointblank-neoforge-26.1.2-2.2.0.jar` (All Rights Reserved — decompiled locally via Vineflower into untracked build workspace `port-src-lan/projects/pointblank/`; no ARR source code or patch diff is included in this repository).
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / JDK `25` / Gradle `9.4.1` (ModDevGradle `2.0.150`).
- **Staged Jar:** `pointblank-neoforge-26.4-2.2.0.jar` (`GL_SCAN=0/0/0/0/0 GL11=0`).

## Port Summary (26.1.2 -> 26.4)
- **Dependencies:** Updated to `geckolib-neoforge-26.4:5.6-alpha-1` (`ControllerState` + `AnimationTimeline.Stage`, `Stage`-aware controller overrides, `AnimationProcessorMixin`), live `player-animation-lib` (`AvatarRenderer`), and `jei-26.4`.
- **RenderPearl & Rendering:**
  - Replaced legacy `MultiBufferSource`, `AbstractTexture`/`DynamicTexture`, and removed 26.1.2 OpenGL/Iris wrappers (`WrappedRenderType`, `WrappedCompositeRenderType`, `BufferSourceProvider`, `RenderTypeMixin`).
  - Migrated all `pointblank` GLSL shaders (`pointblank_aux`, `pointblank_heat_progress`, `pointblank_position_*`, `pointblank:position_*`, `ripple`, `wobble2`) to MC `26.4` Vulkan SPIR-V (`#version 330`, `GL_ARB_separate_shader_objects`, `layout(location = ...)`, `#include <minecraft:dynamictransforms.glsl>` / `<minecraft:projection.glsl>` / `layout(std140)` UBOs).
  - Migrated `VignetteTexture` / `DefaultRenderTypeProvider` to `TextureManager.registerProvider` / `TextureHandle` (`textureView()` / `sampler()`), `AmmoCounterItemLayer` to `SubmitNodeCollector.submitText`, and all rendering calls to `RenderTypes.*`, `PoseStack.rotate(Quaternionfc)`, and `RenderSystem.getModelViewMatrixCopy()`.
- **First-Person Hands & Mixins:**
  - Split `ItemInHandRenderer` hooks onto `FirstPersonHandsAndItems` (tick / offhand mirror / `FirstPersonHandsAndItemsMixin`) and `FirstPersonHandsAndItemsRenderer` (`submitHandsWithItems` / `submitArmWithItem`).
  - Migrated `LivingEntityMixin` gun knockback hooks from `hurtServer` / 3-arg `knockback` to `dealDefaultKnockback` / 5-arg `knockback(double, double, double, DamageSource, float)` in MC `26.4`.
  - Migrated `GuiMixin` target to `net.minecraft.client.gui.Hud`, `AbstractContainerScreenMixin` + `CreativeModeInventoryScreenMixin` + `SlotWidgetMixin` (`getHoveredSlot().slot()`, `slotClicked(SlotWidget, ...)`), `GameRendererMixin` (`render3dHud` `setupPerspective` FOV / PiP pass skip), `ItemStackRenderStateLayerAccessorMixin` + `ItemStackRenderStateMixin` (`ItemQuads` -> `all()`), and `ParticleEngineMixin` + `ParticleGroupAccessor`.
- **UI, Entities, Network, Platform & Input:**
  - Migrated screens/widgets to `GuiGraphicsExtractor` (`extractRenderState`, `extractBackground`, `extractContents`, `extractCarriedItem`, `mc.gui.*`), `InputConstants.isKeyDown(int)`, `Math.clamp`, `BlockSoundSets`, `Entity.getInterpolation()`, `PackMetadataResources` / `ResourcesSupplier`, `RegisterEvent` on `ClientRegistries.*`, `GatherDataEvent.registries()`, `ModConfig.Type.LOCAL`, `FriendlyByteBuf` VarInt collection framing, and `PlayerAnimatorBridge` avatar renderer support.
  - Isolated all client-only registrations and renderers (`BlockEntityRenderer`, `MenuScreens`, `EntityRendererProvider`, `EffectParticleProvider`, `ClientBootstrapEventHandler`, `AddClientReloadListenersEvent`, `RecipesReceivedEvent`) out of `PointBlankMod` into `@Mod(value = "pointblank", dist = Dist.CLIENT)` `PointBlankClientMod` so dedicated servers never classload client renderer types during mod construction.
- **Datapack & Recipes:**
  - Verified all `pointblank:default` recipes match `PointBlankRecipe` / `PointBlankIngredient` (`Codecs.ITEM_STACK_TEMPLATE_CODEC`), moved `loot_tables/chests/village/village_arms_dealer_barn.json` -> `loot_table/`, and updated `advancement/recipes/misc/printer.json` (`recipe_unlocked` `"recipes"` and `inventory_changed` `"items"`).
- **Scopes and reticles (P3s):** `port/tools/patch_swarm_p3s_pointblank_reverse_z_26_4.py` fixes the staged jar. Point Blank's own pipelines still compared depth the pre-reverse-Z way, and four of them set no colour target, so an aimed scope hid the gun, the scope and the reticle (ST AR-15, for example). The scope lens now uses depth instead of the stencil, which `oalgocraft-core` turns off on 26.4. Apply it again after rebuilding the jar.
