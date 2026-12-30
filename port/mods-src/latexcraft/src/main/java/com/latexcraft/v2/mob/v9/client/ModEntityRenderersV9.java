package com.latexcraft.v2.mob.v9.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v9.ModEntitiesV9;
import com.latexcraft.v2.mob.v9.pack.client.ModMobsV9PackClient;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 4 Wave v1.0.67 (V9) Deep-Cavern
 * &amp; Citadel Creatures. Strictly isolated under {@code .client} for dedicated-server side safety.
 */
public final class ModEntityRenderersV9 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    private ModEntityRenderersV9() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        ModMobsV9PackClient.registerLayerDefinitions(event);
    }

    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        // Register all 4 V9 renderers BEFORE attaching ENTITY_RENDERERS to modEventBus
        ModMobsV9PackClient.registerRenderers(ENTITY_RENDERERS, ModEntitiesV9.V9_PACK);
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV9::registerLayerDefinitions);
    }
}
