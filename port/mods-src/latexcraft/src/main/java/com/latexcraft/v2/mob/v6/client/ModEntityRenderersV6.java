package com.latexcraft.v2.mob.v6.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v6.ModEntitiesV6;
import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothEntity;
import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchEntity;
import com.latexcraft.v2.mob.v6.boss.client.AbyssalTrenchBehemothModel;
import com.latexcraft.v2.mob.v6.boss.client.AbyssalTrenchBehemothRenderer;
import com.latexcraft.v2.mob.v6.boss.client.PrismaticGeodeMatriarchModel;
import com.latexcraft.v2.mob.v6.boss.client.PrismaticGeodeMatriarchRenderer;
import com.latexcraft.v2.mob.v6.pack.client.ModMobsV6PackClient;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 6 Wave v1.0.64 (V6) Bosses
 * and Dimension Creatures. Strictly isolated under {@code .client} for dedicated-server safety.
 */
public final class ModEntityRenderersV6 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalTrenchBehemothEntity>>
            ABYSSAL_TRENCH_BEHEMOTH_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV6.ABYSSAL_TRENCH_BEHEMOTH, AbyssalTrenchBehemothRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PrismaticGeodeMatriarchEntity>>
            PRISMATIC_GEODE_MATRIARCH_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV6.PRISMATIC_GEODE_MATRIARCH, PrismaticGeodeMatriarchRenderer::new);

    private ModEntityRenderersV6() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                AbyssalTrenchBehemothModel.LAYER_LOCATION,
                AbyssalTrenchBehemothModel::createBodyLayer
        );
        event.registerLayerDefinition(
                PrismaticGeodeMatriarchModel.LAYER_LOCATION,
                PrismaticGeodeMatriarchModel::createBodyLayer
        );
        ModMobsV6PackClient.registerLayerDefinitions(event);
    }

    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        // Register the 4 V6 pack renderers BEFORE attaching ENTITY_RENDERERS to modEventBus
        ModMobsV6PackClient.registerRenderers(ENTITY_RENDERERS, ModEntitiesV6.V6_PACK);
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV6::registerLayerDefinitions);
    }
}
