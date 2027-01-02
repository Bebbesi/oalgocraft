package com.latexcraft.client.fbx;

import com.latexcraft.LatexCraft;
import com.latexcraft.client.fbx.polish.FbxPolishHooks;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.RenderFrameEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.level.LevelEvent;

/**
 * Single client-only registration hook wiring the entire 3D FBX wearable engine onto NeoForge's
 * mod and game event buses.
 *
 * <p>Call {@link #register(IEventBus)} from {@code LatexClientSetup} (only on {@code Dist.CLIENT}).
 * Safe to invoke whether or not {@code fbxskins}, {@code curios}, or {@code iris} is installed.
 */
public final class FbxClientHooks {
    private static volatile boolean registered;

    private FbxClientHooks() {}

    /**
     * Registers all client event listeners for LatexCraft's FBX wearable engine:
     * <ul>
     *   <li>{@link FbxWearableManager} resource reload listener ({@code AddClientReloadListenersEvent})</li>
     *   <li>{@link FbxWearableRenderData} avatar render-state modifier ({@code RegisterRenderStateModifiersEvent})</li>
     *   <li>{@link FbxWearableLayer} player render layer ({@code EntityRenderersEvent.AddLayers})</li>
     *   <li>{@link GasMaskHudOverlay} first-person visor HUD layer ({@code RegisterHudLayersEvent})</li>
     *   <li>Per-frame matrix pool reset ({@code RenderFrameEvent.Pre}) and entity/level/logout eviction</li>
     * </ul>
     */
    public static synchronized void register(IEventBus modEventBus) {
        if (registered) {
            return;
        }
        registered = true;

        modEventBus.addListener(FbxWearableManager::onAddReloadListeners);
        modEventBus.addListener(FbxWearableRenderData::onRegisterModifiers);
        modEventBus.addListener(FbxWearableLayer::onAddLayers);
        modEventBus.addListener(GasMaskHudOverlay::onRegisterHudLayers);

        FbxPolishHooks.install();

        NeoForge.EVENT_BUS.addListener(FbxClientHooks::onRenderFramePre);
        NeoForge.EVENT_BUS.addListener(FbxClientHooks::onEntityLeaveLevel);
        NeoForge.EVENT_BUS.addListener(FbxClientHooks::onLevelUnload);
        NeoForge.EVENT_BUS.addListener(FbxClientHooks::onClientLogout);

        LatexCraft.LOGGER.info(
                "LatexCraft FBX client hooks registered (fbxskins={})",
                FbxSkinsBridge.isAvailable()
        );
    }

    private static void onRenderFramePre(RenderFrameEvent.Pre event) {
        FbxSkinsBridge.beginFrame();
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (event.getLevel().isClientSide()) {
            FbxBoneAccessor.remove(event.getEntity().getId());
        }
    }

    private static void onLevelUnload(LevelEvent.Unload event) {
        if (event.getLevel().isClientSide()) {
            clearClientTransientCaches();
        }
    }

    private static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        clearClientTransientCaches();
    }

    /**
     * Releases per-session client FBX bone anchors, {@link FbxSkinsRuntime} fast-path
     * {@code SkinModel} slots, and the render thread's {@link FbxRetargeter} {@code WORKSPACE}
     * {@code FastPlanCache} on client disconnect and client level unload.
     */
    static void clearClientTransientCaches() {
        FbxBoneAccessor.clear();
        FbxSkinsBridge.clearRuntimeCaches();
    }
}
