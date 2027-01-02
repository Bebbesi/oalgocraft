package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.aqua.predators.ModAquaPredatorsV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registry for the 3 LatexCraft V3 Deep-Sea
 * Bioluminescent Aquatic Predators. Strictly isolated under {@code .client} for dedicated-server
 * side safety.
 */
public final class ModAquaPredatorsV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private ModAquaPredatorsV3Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(AbyssalAnglerEelModel.LAYER_LOCATION, AbyssalAnglerEelModel::createBodyLayer);
        event.registerLayerDefinition(BiolumLatexSharkModel.LAYER_LOCATION, BiolumLatexSharkModel::createBodyLayer);
        event.registerLayerDefinition(RadiantSeaSerpentModel.LAYER_LOCATION, RadiantSeaSerpentModel::createBodyLayer);
    }

    /** Idempotently attaches all 3 predator renderers and layer definitions on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        DependentDeferredRegister.EntityRenderers entityRenderers =
                DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);
        entityRenderers.registerRenderer(ModAquaPredatorsV3.V3_ABYSSAL_ANGLER_EEL, AbyssalAnglerEelRenderer::new);
        entityRenderers.registerRenderer(ModAquaPredatorsV3.V3_BIOLUM_LATEX_SHARK, BiolumLatexSharkRenderer::new);
        entityRenderers.registerRenderer(ModAquaPredatorsV3.V3_RADIANT_SEA_SERPENT, RadiantSeaSerpentRenderer::new);
        entityRenderers.register(modEventBus);
        modEventBus.addListener(ModAquaPredatorsV3Client::registerLayerDefinitions);
    }
}
