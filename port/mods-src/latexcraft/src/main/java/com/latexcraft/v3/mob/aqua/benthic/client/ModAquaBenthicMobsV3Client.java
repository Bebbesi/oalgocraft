package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.aqua.benthic.ModAquaBenthicMobsV3;
import com.latexcraft.v3.mob.aqua.benthic.RubberShellCrabEntity;
import com.latexcraft.v3.mob.aqua.benthic.ThermalVentPupEntity;
import com.latexcraft.v3.mob.aqua.benthic.TrenchLanternSquidEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 3 V3 Bioluminescent
 * Benthic Aquatic Creatures ({@code v3_trench_lantern_squid}, {@code v3_rubber_shell_crab},
 * {@code v3_thermal_vent_pup}).
 *
 * <p>Strictly isolated inside {@code .client} and invoked exclusively behind
 * {@code FMLEnvironment.getDist().isClient()} via {@code ModV3ClientBootstrap}.
 */
public final class ModAquaBenthicMobsV3Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<TrenchLanternSquidEntity>>
            TRENCH_LANTERN_SQUID_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaBenthicMobsV3.TRENCH_LANTERN_SQUID, TrenchLanternSquidRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RubberShellCrabEntity>>
            RUBBER_SHELL_CRAB_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaBenthicMobsV3.RUBBER_SHELL_CRAB, RubberShellCrabRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ThermalVentPupEntity>>
            THERMAL_VENT_PUP_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaBenthicMobsV3.THERMAL_VENT_PUP, ThermalVentPupRenderer::new);

    private ModAquaBenthicMobsV3Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                TrenchLanternSquidModel.LAYER_LOCATION,
                TrenchLanternSquidModel::createBodyLayer
        );
        event.registerLayerDefinition(
                RubberShellCrabModel.LAYER_LOCATION,
                RubberShellCrabModel::createBodyLayer
        );
        event.registerLayerDefinition(
                ThermalVentPupModel.LAYER_LOCATION,
                ThermalVentPupModel::createBodyLayer
        );
    }

    /** Invoked by {@code ModV3ClientBootstrap} on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModAquaBenthicMobsV3Client::registerLayerDefinitions);
    }
}
