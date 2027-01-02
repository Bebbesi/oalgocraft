package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.CavernMobsIdsV3;
import com.latexcraft.v3.mob.cavern.ModCavernMobsV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 3 V3 Deep Subterranean
 * Cavern Horrors. Strictly isolated inside {@code .client} for dedicated-server side safety.
 *
 * <p>Wired via {@code tools/v3_fragments/lc2_mob_cavern.json} into {@code ModV3ClientBootstrap}.
 */
public final class ModCavernMobsV3Client {

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(CavernMobsIdsV3.MOD_ID);

    static {
        ENTITY_RENDERERS.registerRenderer(ModCavernMobsV3.CAVERN_ECHO_STALKER, CavernEchoStalkerRenderer::new);
        ENTITY_RENDERERS.registerRenderer(ModCavernMobsV3.GOO_MIMIC_CHEST, GooMimicChestRenderer::new);
        ENTITY_RENDERERS.registerRenderer(ModCavernMobsV3.SUBTERRANEAN_DRILL_WORM, SubterraneanDrillWormRenderer::new);
    }

    private ModCavernMobsV3Client() {}

    /**
     * Idempotently registers entity renderers and articulated model layer definitions on
     * {@code Dist.CLIENT}. Null-safe no-op for unit tests.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModCavernMobsV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                CavernEchoStalkerModel.LAYER_LOCATION,
                CavernEchoStalkerModel::createBodyLayer
        );
        event.registerLayerDefinition(
                GooMimicChestModel.LAYER_LOCATION,
                GooMimicChestModel::createBodyLayer
        );
        event.registerLayerDefinition(
                SubterraneanDrillWormModel.LAYER_LOCATION,
                SubterraneanDrillWormModel::createBodyLayer
        );
    }
}
