package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v7.depth.ModMobsV7Depth;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 3 Wave v1.0.65 (V7)
 * Aquatic &amp; Deep-Cavern Creatures. Strictly isolated inside {@code .client}.
 */
public final class ModMobsV7DepthClient {

    private ModMobsV7DepthClient() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                AbyssalRibbonLeviathanModel.LAYER_LOCATION,
                AbyssalRibbonLeviathanModel::createBodyLayer
        );
        event.registerLayerDefinition(
                CavernObsidianBeetleTitanModel.LAYER_LOCATION,
                CavernObsidianBeetleTitanModel::createBodyLayer
        );
        event.registerLayerDefinition(
                BioluminescentCaveAxolotlModel.LAYER_LOCATION,
                BioluminescentCaveAxolotlModel::createBodyLayer
        );
    }

    public static void registerRenderers(
            DependentDeferredRegister.EntityRenderers entityRenderers,
            ModMobsV7Depth.RegisteredMobsV7Depth registered
    ) {
        Objects.requireNonNull(entityRenderers, "entityRenderers must not be null");
        Objects.requireNonNull(registered, "registered V7 depth mob holders must not be null");
        entityRenderers.registerRenderer(registered.abyssalRibbonLeviathan(), AbyssalRibbonLeviathanRenderer::new);
        entityRenderers.registerRenderer(registered.cavernObsidianBeetleTitan(), CavernObsidianBeetleTitanRenderer::new);
        entityRenderers.registerRenderer(registered.bioluminescentCaveAxolotl(), BioluminescentCaveAxolotlRenderer::new);
    }

    public static void register(IEventBus modEventBus, ModMobsV7Depth.RegisteredMobsV7Depth registered) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        Objects.requireNonNull(registered, "registered V7 depth mob holders must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);
        registerRenderers(renderers, registered);
        renderers.register(modEventBus);
        modEventBus.addListener(ModMobsV7DepthClient::registerLayerDefinitions);
    }

    public static void register(IEventBus modEventBus) {
        ModMobsV7Depth.RegisteredMobsV7Depth reg = ModMobsV7Depth.getRegistered();
        if (reg == null) {
            throw new IllegalStateException(
                    "ModMobsV7Depth.register(...) must be invoked before ModMobsV7DepthClient.register(...)");
        }
        register(modEventBus, reg);
    }
}
