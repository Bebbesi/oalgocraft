package com.latexcraft.v2.entity.prowler.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexProwlerModel;
import com.latexcraft.v2.entity.prowler.LatexProwlerEntity;
import com.latexcraft.v2.entity.prowler.ModMobProwlerV2;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model layer registration for {@code latexcraft:latex_prowler}.
 */
public final class ModMobProwlerV2Client {
    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LatexProwlerEntity>>
            LATEX_PROWLER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobProwlerV2.LATEX_PROWLER,
                    LatexProwlerRenderer::new
            );

    private ModMobProwlerV2Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(LatexProwlerModel.LAYER_LOCATION, LatexProwlerModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobProwlerV2Client::registerLayerDefinitions);
    }
}
