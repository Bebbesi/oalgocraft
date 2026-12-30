package com.latexcraft.v2.entity.weaver.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.RubberWeaverModel;
import com.latexcraft.v2.entity.weaver.ModMobWeaverV2;
import com.latexcraft.v2.entity.weaver.RubberWeaverEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model layer registration for {@code latexcraft:rubber_weaver}.
 */
public final class ModMobWeaverV2Client {
    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RubberWeaverEntity>>
            RUBBER_WEAVER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobWeaverV2.RUBBER_WEAVER,
                    RubberWeaverRenderer::new
            );

    private ModMobWeaverV2Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(RubberWeaverModel.LAYER_LOCATION, RubberWeaverModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobWeaverV2Client::registerLayerDefinitions);
    }
}
