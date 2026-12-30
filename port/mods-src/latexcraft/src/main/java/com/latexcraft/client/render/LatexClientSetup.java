package com.latexcraft.client.render;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModIds;
import com.latexcraft.client.fbx.FbxClientHooks;
import com.latexcraft.fluid.client.LiquidLatexFluidClient;
import com.latexcraft.item.weapon.WeaponRegistry;
import com.latexcraft.leash.client.LeashClientHandler;
import com.latexcraft.machine.client.MachineClientSetup;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Unified client-only initialization hook for LatexCraft on MC 26.4 / NeoForge 26.4.
 *
 * <p>Call {@link #initClient(IEventBus)} from {@code LatexCraft}'s constructor strictly behind a
 * {@code Dist.CLIENT} guard (or a {@code @Mod(value = ModIds.MOD_ID, dist = Dist.CLIENT)} entry
 * point) so dedicated servers never load client rendering classes.
 *
 * <p>Wires:
 * <ul>
 *   <li>{@link LatexGooProjectileRenderer} via MC 26.4 {@link DependentDeferredRegister.EntityRenderers}</li>
 *   <li>{@link MachineClientSetup} ({@code VulcanizerScreen})</li>
 *   <li>{@link LiquidLatexFluidClient} (liquid latex fog, tint, and fluid models)</li>
 *   <li>{@link LeashClientHandler} ({@code Shift+K} release keybind &amp; disconnect cache clear)</li>
 *   <li>{@link FbxClientHooks} ({@code FbxWearableManager}, {@code FbxWearableRenderData},
 *       13-slot {@code FbxWearableLayer} + dual collar D-ring anchors, {@code GasMaskHudOverlay},
 *       frame pool &amp; logout cleanup)</li>
 *   <li>{@link LatexArmorLayer} (13-slot glossy vanilla fallback overlays, auto-skipping FBX-rendered slots)</li>
 *   <li>{@link LatexLeashRenderer} (dynamic glossy catenary cords on {@code ExtractLevelRenderStateEvent}
 *       + {@code SubmitCustomGeometryEvent})</li>
 *   <li>{@link LatexItemTints} ({@code latexcraft:latex_color} live inventory dye tint source)</li>
 *   <li>{@link LatexClientFxEvents} (Mirror-Wet glossy glint sparkles &amp; stiletto heel sparks)</li>
 * </ul>
 *
 * <p>Note: {@link LatexParticles} reuses vanilla dust/slime/drip/spark particle types so no custom
 * particle description JSON or {@code ParticleProvider} registration is needed.
 */
public final class LatexClientSetup {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<com.latexcraft.entity.LatexGooProjectileEntity>> LATEX_GOO_PROJECTILE_RENDERER =
            ENTITY_RENDERERS.registerRenderer(
                    WeaponRegistry.LATEX_GOO_PROJECTILE,
                    LatexGooProjectileRenderer::new
            );

    private LatexClientSetup() {}

    /**
     * Idempotent client initialization entry point. Must be invoked on {@code Dist.CLIENT} during
     * mod construction so {@link DependentDeferredRegister} instances attach to {@code modEventBus}
     * before client registry events fire.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }

        // 1. Entity renderers (LatexGooProjectileRenderer)
        ENTITY_RENDERERS.register(modEventBus);

        // 2. Workstation screen (VulcanizerScreen)
        MachineClientSetup.init(modEventBus);

        // 3. Liquid latex client extensions & fluid models
        LiquidLatexFluidClient.registerClientEvents(modEventBus);

        // 4. Collar/Leash client keybind (Shift+K) & disconnect cleanup
        LeashClientHandler.initClient(modEventBus);

        // 5. Soft-integrated 13-slot 3D FBX wearable engine + dual collar D-ring anchors + GasMaskHudOverlay
        //    (safe & crash-free even when fbxskins is NOT installed)
        FbxClientHooks.register(modEventBus);

        // 6. Vanilla fallback 13-slot glossy latex armor/wearable overlay layer
        modEventBus.addListener(LatexArmorLayer::onAddLayers);

        // 7. Dynamic sagging glossy catenary leash cord renderer
        NeoForge.EVENT_BUS.addListener(LatexLeashRenderer::onExtractLevelRenderState);
        NeoForge.EVENT_BUS.addListener(LatexLeashRenderer::onSubmitCustomGeometry);

        // 8. Live inventory/hotbar/GUI wearable dye tint source (latexcraft:latex_color)
        LatexItemTints.register(modEventBus);

        // 9. Client ambient FX (Mirror-Wet glossy glint sparkles & stiletto heel sparks)
        LatexClientFxEvents.register();

        // 10. The Latex Codex client-only double-page guidebook opener bridge
        com.latexcraft.book.LatexCodexOpener.registerClientHandler(
                com.latexcraft.book.client.LatexCodexClient::openScreen
        );

        LatexCraft.LOGGER.info("LatexCraft client rendering & FX initialized");
    }

    /** Returns {@code true} if {@link #initClient(IEventBus)} has already executed. */
    public static boolean isInitialized() {
        return INITIALIZED.get();
    }
}
