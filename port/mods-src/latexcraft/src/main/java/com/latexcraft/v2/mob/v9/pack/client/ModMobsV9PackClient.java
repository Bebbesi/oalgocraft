package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v9.pack.ModMobsV9Pack;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 4 Wave {@code v1.0.67}
 * (V9) Deep-Cavern &amp; Citadel Creatures. Strictly isolated inside {@code .client} for
 * dedicated-server side safety.
 */
public final class ModMobsV9PackClient {

    private ModMobsV9PackClient() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                GeodeCrystalCrabModel.LAYER_LOCATION,
                GeodeCrystalCrabModel::createBodyLayer
        );
        event.registerLayerDefinition(
                AbyssalMagmaSalamanderModel.LAYER_LOCATION,
                AbyssalMagmaSalamanderModel::createBodyLayer
        );
        event.registerLayerDefinition(
                VelvetSporeDrifterModel.LAYER_LOCATION,
                VelvetSporeDrifterModel::createBodyLayer
        );
        event.registerLayerDefinition(
                ObsidianGargoyleStalkerModel.LAYER_LOCATION,
                ObsidianGargoyleStalkerModel::createBodyLayer
        );
    }

    public static void registerRenderers(
            DependentDeferredRegister.EntityRenderers entityRenderers,
            ModMobsV9Pack.RegisteredMobsV9Pack registered
    ) {
        Objects.requireNonNull(entityRenderers, "entityRenderers must not be null");
        Objects.requireNonNull(registered, "registered V9 mob holders must not be null");
        entityRenderers.registerRenderer(registered.geodeCrystalCrab(), GeodeCrystalCrabRenderer::new);
        entityRenderers.registerRenderer(registered.abyssalMagmaSalamander(), AbyssalMagmaSalamanderRenderer::new);
        entityRenderers.registerRenderer(registered.velvetSporeDrifter(), VelvetSporeDrifterRenderer::new);
        entityRenderers.registerRenderer(registered.obsidianGargoyleStalker(), ObsidianGargoyleStalkerRenderer::new);
    }

    public static void register(IEventBus modEventBus, ModMobsV9Pack.RegisteredMobsV9Pack registered) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        Objects.requireNonNull(registered, "registered V9 mob holders must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);
        registerRenderers(renderers, registered);
        renderers.register(modEventBus);
        modEventBus.addListener(ModMobsV9PackClient::registerLayerDefinitions);
    }

    public static void register(IEventBus modEventBus) {
        ModMobsV9Pack.RegisteredMobsV9Pack reg = ModMobsV9Pack.getRegistered();
        if (reg == null) {
            throw new IllegalStateException(
                    "ModMobsV9Pack.register(...) must be invoked before ModMobsV9PackClient.register(...)");
        }
        register(modEventBus, reg);
    }
}
