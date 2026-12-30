package com.latexcraft.v2.entity.swooper.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.GooSwooperModel;
import com.latexcraft.v2.entity.swooper.GooSwooperEntity;
import com.latexcraft.v2.entity.swooper.ModMobSwooperV2;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model layer registration for {@code latexcraft:goo_swooper}.
 */
public final class ModMobSwooperV2Client {
    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<GooSwooperEntity>>
            GOO_SWOOPER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobSwooperV2.GOO_SWOOPER,
                    GooSwooperRenderer::new
            );

    private ModMobSwooperV2Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(GooSwooperModel.LAYER_LOCATION, GooSwooperModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobSwooperV2Client::registerLayerDefinitions);
    }
}
