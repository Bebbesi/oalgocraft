package com.latexcraft.v2.entity.juggernaut.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.VulcanizedJuggernautModel;
import com.latexcraft.v2.entity.juggernaut.ModMobJuggernautV2;
import com.latexcraft.v2.entity.juggernaut.VulcanizedJuggernautEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and model-layer registration for {@code latexcraft:vulcanized_juggernaut}.
 */
public final class ModMobJuggernautV2Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VulcanizedJuggernautEntity>>
            VULCANIZED_JUGGERNAUT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobJuggernautV2.VULCANIZED_JUGGERNAUT,
                    VulcanizedJuggernautRenderer::new);

    private ModMobJuggernautV2Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                VulcanizedJuggernautModel.LAYER_LOCATION,
                VulcanizedJuggernautModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobJuggernautV2Client::registerLayerDefinitions);
    }
}
