package com.latexcraft.v2.mob.v5.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v5.ModEntitiesV5;
import com.latexcraft.v2.mob.v5.abyss.AbyssalAnglerLeviathanEntity;
import com.latexcraft.v2.mob.v5.abyss.CoralMimicCrabEntity;
import com.latexcraft.v2.mob.v5.abyss.client.AbyssalAnglerLeviathanModel;
import com.latexcraft.v2.mob.v5.abyss.client.AbyssalAnglerLeviathanRenderer;
import com.latexcraft.v2.mob.v5.abyss.client.CoralMimicCrabModel;
import com.latexcraft.v2.mob.v5.abyss.client.CoralMimicCrabRenderer;
import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressEntity;
import com.latexcraft.v2.mob.v5.boss.VulcanizedTitanColossusEntity;
import com.latexcraft.v2.mob.v5.boss.client.AbyssalObsidianEmpressModel;
import com.latexcraft.v2.mob.v5.boss.client.AbyssalObsidianEmpressRenderer;
import com.latexcraft.v2.mob.v5.boss.client.VulcanizedTitanColossusModel;
import com.latexcraft.v2.mob.v5.boss.client.VulcanizedTitanColossusRenderer;
import com.latexcraft.v2.mob.v5.hunter.AmethystMimicSentinelEntity;
import com.latexcraft.v2.mob.v5.hunter.ObsidianSkyWyvernEntity;
import com.latexcraft.v2.mob.v5.hunter.client.AmethystMimicSentinelModel;
import com.latexcraft.v2.mob.v5.hunter.client.AmethystMimicSentinelRenderer;
import com.latexcraft.v2.mob.v5.hunter.client.ObsidianSkyWyvernModel;
import com.latexcraft.v2.mob.v5.hunter.client.ObsidianSkyWyvernRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 6 Wave v1.0.63 (V5) Apex
 * Bosses and Dimension Predators. Strictly isolated under {@code .client} for dedicated-server
 * side safety.
 */
public final class ModEntityRenderersV5 {
    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalObsidianEmpressEntity>>
            ABYSSAL_OBSIDIAN_EMPRESS_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV5.ABYSSAL_OBSIDIAN_EMPRESS, AbyssalObsidianEmpressRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VulcanizedTitanColossusEntity>>
            VULCANIZED_TITAN_COLOSSUS_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV5.VULCANIZED_TITAN_COLOSSUS, VulcanizedTitanColossusRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalAnglerLeviathanEntity>>
            ABYSSAL_ANGLER_LEVIATHAN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV5.ABYSSAL_ANGLER_LEVIATHAN, AbyssalAnglerLeviathanRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CoralMimicCrabEntity>>
            CORAL_MIMIC_CRAB_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV5.CORAL_MIMIC_CRAB, CoralMimicCrabRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ObsidianSkyWyvernEntity>>
            OBSIDIAN_SKY_WYVERN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV5.OBSIDIAN_SKY_WYVERN, ObsidianSkyWyvernRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AmethystMimicSentinelEntity>>
            AMETHYST_MIMIC_SENTINEL_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV5.AMETHYST_MIMIC_SENTINEL, AmethystMimicSentinelRenderer::new);

    private ModEntityRenderersV5() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(AbyssalObsidianEmpressModel.LAYER_LOCATION, AbyssalObsidianEmpressModel::createBodyLayer);
        event.registerLayerDefinition(VulcanizedTitanColossusModel.LAYER_LOCATION, VulcanizedTitanColossusModel::createBodyLayer);
        event.registerLayerDefinition(AbyssalAnglerLeviathanModel.LAYER_LOCATION, AbyssalAnglerLeviathanModel::createBodyLayer);
        event.registerLayerDefinition(CoralMimicCrabModel.LAYER_LOCATION, CoralMimicCrabModel::createBodyLayer);
        event.registerLayerDefinition(ObsidianSkyWyvernModel.LAYER_LOCATION, ObsidianSkyWyvernModel::createBodyLayer);
        event.registerLayerDefinition(AmethystMimicSentinelModel.LAYER_LOCATION, AmethystMimicSentinelModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV5::registerLayerDefinitions);
    }
}
