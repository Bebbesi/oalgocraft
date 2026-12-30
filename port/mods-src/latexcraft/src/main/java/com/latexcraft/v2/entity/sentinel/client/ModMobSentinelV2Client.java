package com.latexcraft.v2.entity.sentinel.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.SpireSentinelModel;
import com.latexcraft.v2.entity.sentinel.ModMobSentinelV2;
import com.latexcraft.v2.entity.sentinel.SpireSentinelEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and model-layer registration for {@code latexcraft:spire_sentinel}.
 */
public final class ModMobSentinelV2Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<SpireSentinelEntity>>
            SPIRE_SENTINEL_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobSentinelV2.SPIRE_SENTINEL,
                    SpireSentinelRenderer::new);

    private ModMobSentinelV2Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                SpireSentinelModel.LAYER_LOCATION,
                SpireSentinelModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobSentinelV2Client::registerLayerDefinitions);
    }
}
