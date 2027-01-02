package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.aqua.reef.ModAquaReefMobsV3;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} bootstrap for all 3 V3 Bioluminescent Reef
 * Aquatic Creatures ({@code lc2-aqua-reef-life}).
 *
 * <p>Strictly isolated inside {@code com.latexcraft.v3.mob.aqua.reef.client} for dedicated-server
 * side safety. Wired via {@code tools/v3_fragments/lc2_aqua_reef_life.json}.
 */
public final class ModAquaReefMobsV3Client {

    private ModAquaReefMobsV3Client() {}

    /** Registers model layer definitions and entity renderers on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);
        renderers.registerRenderer(ModAquaReefMobsV3.CRYSTAL_REEF_SEAHORSE, CrystalReefSeahorseRenderer::new);
        renderers.registerRenderer(ModAquaReefMobsV3.PHOSPHOR_NAUTILUS, PhosphorNautilusRenderer::new);
        renderers.registerRenderer(ModAquaReefMobsV3.GLOWING_SEA_DRAGON, GlowingSeaDragonRenderer::new);
        renderers.register(modEventBus);
        modEventBus.addListener(ModAquaReefMobsV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                CrystalReefSeahorseModel.LAYER_LOCATION,
                CrystalReefSeahorseModel::createBodyLayer
        );
        event.registerLayerDefinition(
                PhosphorNautilusModel.LAYER_LOCATION,
                PhosphorNautilusModel::createBodyLayer
        );
        event.registerLayerDefinition(
                GlowingSeaDragonModel.LAYER_LOCATION,
                GlowingSeaDragonModel::createBodyLayer
        );
    }
}
