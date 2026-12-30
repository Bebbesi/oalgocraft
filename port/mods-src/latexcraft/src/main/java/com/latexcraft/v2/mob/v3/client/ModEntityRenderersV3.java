package com.latexcraft.v2.mob.v3.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v3.ModEntitiesV3;
import com.latexcraft.v2.mob.v3.aquatic.GooJellyfishEntity;
import com.latexcraft.v2.mob.v3.aquatic.LatexMantaRayEntity;
import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
import com.latexcraft.v2.mob.v3.aquatic.client.GooJellyfishModel;
import com.latexcraft.v2.mob.v3.aquatic.client.GooJellyfishRenderer;
import com.latexcraft.v2.mob.v3.aquatic.client.LatexMantaRayModel;
import com.latexcraft.v2.mob.v3.aquatic.client.LatexMantaRayRenderer;
import com.latexcraft.v2.mob.v3.aquatic.client.ObsidianEelSerpentModel;
import com.latexcraft.v2.mob.v3.aquatic.client.ObsidianEelSerpentRenderer;
import com.latexcraft.v2.mob.v3.aquatic.client.PearlescentNautilusModel;
import com.latexcraft.v2.mob.v3.aquatic.client.PearlescentNautilusRenderer;
import com.latexcraft.v2.mob.v3.boss.AbyssalTentacleSovereignEntity;
import com.latexcraft.v2.mob.v3.boss.CavernBroodMotherEntity;
import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenEntity;
import com.latexcraft.v2.mob.v3.boss.CrimsonSeraphHydraEntity;
import com.latexcraft.v2.mob.v3.boss.client.AbyssalTentacleSovereignModel;
import com.latexcraft.v2.mob.v3.boss.client.AbyssalTentacleSovereignRenderer;
import com.latexcraft.v2.mob.v3.boss.client.CavernBroodMotherModel;
import com.latexcraft.v2.mob.v3.boss.client.CavernBroodMotherRenderer;
import com.latexcraft.v2.mob.v3.boss.client.ChromeArchitectWardenModel;
import com.latexcraft.v2.mob.v3.boss.client.ChromeArchitectWardenRenderer;
import com.latexcraft.v2.mob.v3.boss.client.CrimsonSeraphHydraModel;
import com.latexcraft.v2.mob.v3.boss.client.CrimsonSeraphHydraRenderer;
import com.latexcraft.v2.mob.v3.cave.BasaltBurrowerEntity;
import com.latexcraft.v2.mob.v3.cave.CavernSporeStalkerEntity;
import com.latexcraft.v2.mob.v3.cave.CrystalGolemCrawlerEntity;
import com.latexcraft.v2.mob.v3.cave.StalactiteLurkerEntity;
import com.latexcraft.v2.mob.v3.cave.client.BasaltBurrowerModel;
import com.latexcraft.v2.mob.v3.cave.client.BasaltBurrowerRenderer;
import com.latexcraft.v2.mob.v3.cave.client.CavernSporeStalkerModel;
import com.latexcraft.v2.mob.v3.cave.client.CavernSporeStalkerRenderer;
import com.latexcraft.v2.mob.v3.cave.client.CrystalGolemCrawlerModel;
import com.latexcraft.v2.mob.v3.cave.client.CrystalGolemCrawlerRenderer;
import com.latexcraft.v2.mob.v3.cave.client.StalactiteLurkerModel;
import com.latexcraft.v2.mob.v3.cave.client.StalactiteLurkerRenderer;
import com.latexcraft.v2.mob.v3.tentacle.AbyssalKrakenSpawnEntity;
import com.latexcraft.v2.mob.v3.tentacle.LatexTendrilHorrorEntity;
import com.latexcraft.v2.mob.v3.tentacle.VelvetLasherPolypEntity;
import com.latexcraft.v2.mob.v3.tentacle.client.AbyssalKrakenSpawnModel;
import com.latexcraft.v2.mob.v3.tentacle.client.AbyssalKrakenSpawnRenderer;
import com.latexcraft.v2.mob.v3.tentacle.client.LatexTendrilHorrorModel;
import com.latexcraft.v2.mob.v3.tentacle.client.LatexTendrilHorrorRenderer;
import com.latexcraft.v2.mob.v3.tentacle.client.VelvetLasherPolypModel;
import com.latexcraft.v2.mob.v3.tentacle.client.VelvetLasherPolypRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 15 Track E (V3) species and
 * multi-phase bosses. Strictly isolated under {@code .client} for dedicated-server side safety.
 */
public final class ModEntityRenderersV3 {
    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    // 4 Aquatic Renderers
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LatexMantaRayEntity>>
            LATEX_MANTA_RAY_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.LATEX_MANTA_RAY, LatexMantaRayRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<GooJellyfishEntity>>
            GOO_JELLYFISH_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.GOO_JELLYFISH, GooJellyfishRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ObsidianEelSerpentEntity>>
            OBSIDIAN_EEL_SERPENT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.OBSIDIAN_EEL_SERPENT, ObsidianEelSerpentRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PearlescentNautilusEntity>>
            PEARLESCENT_NAUTILUS_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.PEARLESCENT_NAUTILUS, PearlescentNautilusRenderer::new);

    // 4 Cave Monster Renderers
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<StalactiteLurkerEntity>>
            STALACTITE_LURKER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.STALACTITE_LURKER, StalactiteLurkerRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CrystalGolemCrawlerEntity>>
            CRYSTAL_GOLEM_CRAWLER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.CRYSTAL_GOLEM_CRAWLER, CrystalGolemCrawlerRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CavernSporeStalkerEntity>>
            CAVERN_SPORE_STALKER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.CAVERN_SPORE_STALKER, CavernSporeStalkerRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<BasaltBurrowerEntity>>
            BASALT_BURROWER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.BASALT_BURROWER, BasaltBurrowerRenderer::new);

    // 3 Tentacled Horror Renderers
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LatexTendrilHorrorEntity>>
            LATEX_TENDRIL_HORROR_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.LATEX_TENDRIL_HORROR, LatexTendrilHorrorRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VelvetLasherPolypEntity>>
            VELVET_LASHER_POLYP_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.VELVET_LASHER_POLYP, VelvetLasherPolypRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalKrakenSpawnEntity>>
            ABYSSAL_KRAKEN_SPAWN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.ABYSSAL_KRAKEN_SPAWN, AbyssalKrakenSpawnRenderer::new);

    // 4 Dedicated Multi-Phase Boss Renderers
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalTentacleSovereignEntity>>
            ABYSSAL_TENTACLE_SOVEREIGN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.ABYSSAL_TENTACLE_SOVEREIGN, AbyssalTentacleSovereignRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CavernBroodMotherEntity>>
            CAVERN_BROOD_MOTHER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.CAVERN_BROOD_MOTHER, CavernBroodMotherRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ChromeArchitectWardenEntity>>
            CHROME_ARCHITECT_WARDEN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.CHROME_ARCHITECT_WARDEN, ChromeArchitectWardenRenderer::new);
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CrimsonSeraphHydraEntity>>
            CRIMSON_SERAPH_HYDRA_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV3.CRIMSON_SERAPH_HYDRA, CrimsonSeraphHydraRenderer::new);

    private ModEntityRenderersV3() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(LatexMantaRayModel.LAYER_LOCATION, LatexMantaRayModel::createBodyLayer);
        event.registerLayerDefinition(GooJellyfishModel.LAYER_LOCATION, GooJellyfishModel::createBodyLayer);
        event.registerLayerDefinition(ObsidianEelSerpentModel.LAYER_LOCATION, ObsidianEelSerpentModel::createBodyLayer);
        event.registerLayerDefinition(PearlescentNautilusModel.LAYER_LOCATION, PearlescentNautilusModel::createBodyLayer);
        event.registerLayerDefinition(StalactiteLurkerModel.LAYER_LOCATION, StalactiteLurkerModel::createBodyLayer);
        event.registerLayerDefinition(CrystalGolemCrawlerModel.LAYER_LOCATION, CrystalGolemCrawlerModel::createBodyLayer);
        event.registerLayerDefinition(CavernSporeStalkerModel.LAYER_LOCATION, CavernSporeStalkerModel::createBodyLayer);
        event.registerLayerDefinition(BasaltBurrowerModel.LAYER_LOCATION, BasaltBurrowerModel::createBodyLayer);
        event.registerLayerDefinition(LatexTendrilHorrorModel.LAYER_LOCATION, LatexTendrilHorrorModel::createBodyLayer);
        event.registerLayerDefinition(VelvetLasherPolypModel.LAYER_LOCATION, VelvetLasherPolypModel::createBodyLayer);
        event.registerLayerDefinition(AbyssalKrakenSpawnModel.LAYER_LOCATION, AbyssalKrakenSpawnModel::createBodyLayer);
        event.registerLayerDefinition(AbyssalTentacleSovereignModel.LAYER_LOCATION, AbyssalTentacleSovereignModel::createBodyLayer);
        event.registerLayerDefinition(CavernBroodMotherModel.LAYER_LOCATION, CavernBroodMotherModel::createBodyLayer);
        event.registerLayerDefinition(ChromeArchitectWardenModel.LAYER_LOCATION, ChromeArchitectWardenModel::createBodyLayer);
        event.registerLayerDefinition(CrimsonSeraphHydraModel.LAYER_LOCATION, CrimsonSeraphHydraModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV3::registerLayerDefinitions);
    }
}
