package com.latexcraft.v2.mob.v7.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v7.ModEntitiesV7;
import com.latexcraft.v2.mob.v7.canopy.client.ModMobsV7CanopyClient;
import com.latexcraft.v2.mob.v7.depth.client.ModMobsV7DepthClient;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 6 Wave v1.0.65 (V7) Dimension
 * Creatures (3 Aquatic &amp; Deep-Cavern + 3 Tentacled &amp; Sky Canopy). Strictly isolated under
 * {@code .client} for dedicated-server side safety.
 */
public final class ModEntityRenderersV7 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    private ModEntityRenderersV7() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        ModMobsV7DepthClient.registerLayerDefinitions(event);
        ModMobsV7CanopyClient.registerLayerDefinitions(event);
    }

    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        // Register all 6 V7 renderers BEFORE attaching ENTITY_RENDERERS to modEventBus
        ModMobsV7DepthClient.registerRenderers(ENTITY_RENDERERS, ModEntitiesV7.V7_DEPTH);
        ModMobsV7CanopyClient.registerRenderers(ENTITY_RENDERERS, ModEntitiesV7.V7_CANOPY);
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV7::registerLayerDefinitions);
    }
}
