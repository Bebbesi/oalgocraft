package com.latexcraft.v2.entity.hound.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.AbyssalGooHoundModel;
import com.latexcraft.v2.entity.hound.AbyssalGooHoundEntity;
import com.latexcraft.v2.entity.hound.ModMobHoundV2;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and model-layer registration for {@code latexcraft:abyssal_goo_hound}.
 */
public final class ModMobHoundV2Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalGooHoundEntity>>
            ABYSSAL_GOO_HOUND_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobHoundV2.ABYSSAL_GOO_HOUND,
                    AbyssalGooHoundRenderer::new);

    private ModMobHoundV2Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                AbyssalGooHoundModel.LAYER_LOCATION,
                AbyssalGooHoundModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobHoundV2Client::registerLayerDefinitions);
    }
}
