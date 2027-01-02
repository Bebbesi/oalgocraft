package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.ModLushMobsV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 4 Dense Lush Rainforest
 * &amp; Canopy Creatures ({@code com.latexcraft.v3.mob.lush.client}).
 *
 * <p>Strictly isolated inside a {@code .client} package for dedicated-server side safety and
 * invoked by {@code ModV3ClientBootstrap} strictly under {@code FMLEnvironment.getDist().isClient()}.
 */
public final class ModLushMobsV3Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);

    static {
        ENTITY_RENDERERS.registerRenderer(ModLushMobsV3.RUBBER_VINE_LURKER, RubberVineLurkerRenderer::new);
        ENTITY_RENDERERS.registerRenderer(ModLushMobsV3.CANOPY_LATEX_GLIDER, CanopyLatexGliderRenderer::new);
        ENTITY_RENDERERS.registerRenderer(ModLushMobsV3.AMBER_SAP_BEETLE, AmberSapBeetleRenderer::new);
        ENTITY_RENDERERS.registerRenderer(ModLushMobsV3.VELVET_STALKER_LYNX, VelvetStalkerLynxRenderer::new);
    }

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private ModLushMobsV3Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                RubberVineLurkerModel.LAYER_LOCATION,
                RubberVineLurkerModel::createBodyLayer
        );
        event.registerLayerDefinition(
                CanopyLatexGliderModel.LAYER_LOCATION,
                CanopyLatexGliderModel::createBodyLayer
        );
        event.registerLayerDefinition(
                AmberSapBeetleModel.LAYER_LOCATION,
                AmberSapBeetleModel::createBodyLayer
        );
        event.registerLayerDefinition(
                VelvetStalkerLynxModel.LAYER_LOCATION,
                VelvetStalkerLynxModel::createBodyLayer
        );
    }

    /**
     * Idempotently attaches all 4 lush entity renderers and model layer definitions to the mod
     * event bus. Safely no-ops on {@code null} for pure-Java contract tests.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModLushMobsV3Client::registerLayerDefinitions);
    }
}
