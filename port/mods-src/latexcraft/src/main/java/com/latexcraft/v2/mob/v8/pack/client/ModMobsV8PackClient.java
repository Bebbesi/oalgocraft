package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v8.pack.ModMobsV8Pack;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 4 Wave {@code v1.0.66}
 * (V8) Exotic Dimension Creatures. Strictly isolated inside {@code .client} for dedicated-server
 * side safety.
 */
public final class ModMobsV8PackClient {

    private ModMobsV8PackClient() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                AmethystCrystalFoxModel.LAYER_LOCATION,
                AmethystCrystalFoxModel::createBodyLayer
        );
        event.registerLayerDefinition(
                ObsidianLanternOwlModel.LAYER_LOCATION,
                ObsidianLanternOwlModel::createBodyLayer
        );
        event.registerLayerDefinition(
                CrimsonCavernSerpentModel.LAYER_LOCATION,
                CrimsonCavernSerpentModel::createBodyLayer
        );
        event.registerLayerDefinition(
                PearlescentJellyLeviathanModel.LAYER_LOCATION,
                PearlescentJellyLeviathanModel::createBodyLayer
        );
    }

    public static void registerRenderers(
            DependentDeferredRegister.EntityRenderers entityRenderers,
            ModMobsV8Pack.RegisteredMobsV8Pack registered
    ) {
        Objects.requireNonNull(entityRenderers, "entityRenderers must not be null");
        Objects.requireNonNull(registered, "registered V8 mob holders must not be null");
        entityRenderers.registerRenderer(registered.amethystCrystalFox(), AmethystCrystalFoxRenderer::new);
        entityRenderers.registerRenderer(registered.obsidianLanternOwl(), ObsidianLanternOwlRenderer::new);
        entityRenderers.registerRenderer(registered.crimsonCavernSerpent(), CrimsonCavernSerpentRenderer::new);
        entityRenderers.registerRenderer(registered.pearlescentJellyLeviathan(), PearlescentJellyLeviathanRenderer::new);
    }

    public static void register(IEventBus modEventBus, ModMobsV8Pack.RegisteredMobsV8Pack registered) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        Objects.requireNonNull(registered, "registered V8 mob holders must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);
        registerRenderers(renderers, registered);
        renderers.register(modEventBus);
        modEventBus.addListener(ModMobsV8PackClient::registerLayerDefinitions);
    }

    public static void register(IEventBus modEventBus) {
        ModMobsV8Pack.RegisteredMobsV8Pack reg = ModMobsV8Pack.getRegistered();
        if (reg == null) {
            throw new IllegalStateException(
                    "ModMobsV8Pack.register(...) must be invoked before ModMobsV8PackClient.register(...)");
        }
        register(modEventBus, reg);
    }
}
